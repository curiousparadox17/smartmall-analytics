/*
 * SmartMall Analytics - ESP32 IoT Entrance Gate Firmware
 * Hardware: ESP32 DevKit + HC-SR04 Ultrasonic Sensor + Red LED + Green LED
 *
 * WIRING SUMMARY (see hardware_wiring.md for full schematic):
 *   HC-SR04 VCC  -> 5V (VIN)
 *   HC-SR04 GND  -> GND
 *   HC-SR04 TRIG -> GPIO 5
 *   HC-SR04 ECHO -> 5V-to-3.3V VOLTAGE DIVIDER -> GPIO 18
 *                   [ECHO] --(1k ohm)-- [GPIO 18] --(2k ohm)-- [GND]
 *                   WARNING: NEVER connect HC-SR04 5V ECHO directly to ESP32 GPIO!
 *   Green LED (+)-> 220 ohm resistor -> GPIO 19  (cathode -> GND)
 *   Red LED (+)  -> 220 ohm resistor -> GPIO 21  (cathode -> GND)
 *
 * Required Board Package: esp32 by Espressif Systems (Arduino IDE Boards Manager)
 * Uses built-in WiFi.h and HTTPClient.h (no external third-party libraries needed).
 */

#include <WiFi.h>
#include <HTTPClient.h>

// ===================== USER CONFIGURATION =====================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Do NOT use 127.0.0.1 or localhost on the ESP32!
// Use your laptop's local Wi-Fi IPv4 address (detected: 192.168.1.7).
const char* SERVER_HOST   = "192.168.1.7";
const int   SERVER_PORT   = 5000;
const char* API_ENDPOINT  = "/api/hardware/sensor-data";
const char* DEVICE_ID     = "ESP32-GATE-01";

// Sensor & Occupancy Configuration (synced dynamically with backend response)
float DETECTION_RANGE_CM     = 80.0;       // Presence detected if distance <= 80 cm
unsigned long DEBOUNCE_MS    = 3000;       // 3s cooldown to avoid double-counting same person
int OCCUPANCY_THRESHOLD      = 10;         // Red LED turns ON when entrance_events_count > threshold
unsigned long SEND_INTERVAL_MS = 2000;     // Send reading to backend every 2 seconds
// ==============================================================

// Pin Definitions
const int TRIG_PIN      = 5;
const int ECHO_PIN      = 18;
const int GREEN_LED_PIN = 19;
const int RED_LED_PIN   = 21;

// Runtime State
unsigned long lastSendTime       = 0;
unsigned long lastDetectionTime  = 0;
unsigned long lastWifiAttempt    = 0;
int localEntranceCount           = 0;
bool redLedActive                = false;

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;

  Serial.print("[WiFi] Connecting to ");
  Serial.println(WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 10000) {
    delay(250);
    Serial.print(".");
  }
  Serial.println();

  if (WiFi.status() == WL_CONNECTED) {
    Serial.print("[WiFi] Connected! ESP32 IP: ");
    Serial.println(WiFi.localIP());
  } else {
    Serial.println("[WiFi] Connection failed. Will retry automatically.");
  }
}

float readUltrasonicDistanceCm() {
  // Ensure clean trigger pulse
  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(2);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(10);
  digitalWrite(TRIG_PIN, LOW);

  // 30ms timeout (~515 cm max range)
  unsigned long duration = pulseIn(ECHO_PIN, HIGH, 30000);
  if (duration == 0) {
    return 400.0; // Out of range / clear corridor
  }
  float distance = (duration * 0.0343f) / 2.0f;
  if (distance < 0.0f) distance = 0.0f;
  if (distance > 400.0f) distance = 400.0f;
  return distance;
}

void updateLeds(bool isHighOccupancy) {
  redLedActive = isHighOccupancy;
  if (isHighOccupancy) {
    digitalWrite(RED_LED_PIN, HIGH);
    digitalWrite(GREEN_LED_PIN, LOW);
  } else {
    digitalWrite(RED_LED_PIN, LOW);
    digitalWrite(GREEN_LED_PIN, HIGH);
  }
}

int parseJsonInt(const String& json, const char* key, int fallback) {
  String pattern = String("\"") + key + "\":";
  int idx = json.indexOf(pattern);
  if (idx < 0) return fallback;
  int start = idx + pattern.length();
  while (start < (int)json.length() && json[start] == ' ') start++;
  int end = start;
  while (end < (int)json.length() && (isDigit(json[end]) || json[end] == '-')) end++;
  if (end == start) return fallback;
  return json.substring(start, end).toInt();
}

void syncFromBackendResponse(const String& body) {
  // Keep ESP32 LEDs & threshold synchronized with admin dashboard settings
  if (body.indexOf("\"led_state\":\"RED\"") >= 0 || body.indexOf("\"led_state\": \"RED\"") >= 0) {
    updateLeds(true);
  } else if (body.indexOf("\"led_state\":\"GREEN\"") >= 0 || body.indexOf("\"led_state\": \"GREEN\"") >= 0) {
    updateLeds(false);
  }
  OCCUPANCY_THRESHOLD = parseJsonInt(body, "occupancy_threshold", OCCUPANCY_THRESHOLD);
  localEntranceCount  = parseJsonInt(body, "entrance_events_count", localEntranceCount);
  int rangeCm         = parseJsonInt(body, "detection_range_cm", (int)DETECTION_RANGE_CM);
  if (rangeCm >= 5 && rangeCm <= 400) DETECTION_RANGE_CM = (float)rangeCm;
  int debSec          = parseJsonInt(body, "debounce_seconds", (int)(DEBOUNCE_MS / 1000));
  if (debSec >= 1 && debSec <= 60) DEBOUNCE_MS = (unsigned long)debSec * 1000UL;
}

void sendSensorReading(float distanceCm, bool presenceDetected) {
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[HTTP] Skipped POST - WiFi disconnected.");
    return;
  }

  HTTPClient http;
  String url = String("http://") + SERVER_HOST + ":" + String(SERVER_PORT) + API_ENDPOINT;
  http.begin(url);
  http.setTimeout(4000);
  http.addHeader("Content-Type", "application/json");

  char payload[256];
  snprintf(
    payload,
    sizeof(payload),
    "{\"device_id\":\"%s\",\"distance_cm\":%.1f,\"presence_detected\":%s,\"timestamp\":\"%lu\",\"device_status\":\"Online\"}",
    DEVICE_ID,
    distanceCm,
    presenceDetected ? "true" : "false",
    millis()
  );

  int httpCode = http.POST(payload);
  if (httpCode > 0) {
    String response = http.getString();
    Serial.printf("[HTTP %d] Sent: %s\n", httpCode, payload);
    if (httpCode == 200 || httpCode == 201) {
      syncFromBackendResponse(response);
    }
  } else {
    Serial.printf("[HTTP ERROR] Failed to POST to %s (%s)\n", url.c_str(), http.errorToString(httpCode).c_str());
  }
  http.end();
}

void setup() {
  Serial.begin(115200);
  delay(300);
  Serial.println("\n=== SmartMall ESP32 IoT Entrance Monitor Booting ===");

  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(GREEN_LED_PIN, OUTPUT);
  pinMode(RED_LED_PIN, OUTPUT);

  // Start in normal GREEN state
  updateLeds(false);
  connectWiFi();
}

void loop() {
  unsigned long now = millis();

  // Automatic Wi-Fi reconnection check every 10 seconds
  if (WiFi.status() != WL_CONNECTED && (now - lastWifiAttempt >= 10000)) {
    lastWifiAttempt = now;
    connectWiFi();
  }

  float distanceCm = readUltrasonicDistanceCm();
  bool presence = (distanceCm <= DETECTION_RANGE_CM);
  bool debouncedNewEvent = false;

  // Local debounce check + immediate LED feedback
  if (presence && (now - lastDetectionTime >= DEBOUNCE_MS)) {
    lastDetectionTime = now;
    localEntranceCount++;
    debouncedNewEvent = true;
    Serial.printf("[SENSOR] Presence counted! Distance: %.1f cm | Local Count: %d\n", distanceCm, localEntranceCount);
    updateLeds(localEntranceCount > OCCUPANCY_THRESHOLD);
  }

  // Send immediately on a new debounced detection or every SEND_INTERVAL_MS
  if (debouncedNewEvent || (now - lastSendTime >= SEND_INTERVAL_MS)) {
    lastSendTime = now;
    sendSensorReading(distanceCm, presence);
  }

  delay(120);
}
