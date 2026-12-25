# IoT Hardware Setup & API Documentation

This guide explains how to connect your physical **ESP32 + HC-SR04 + LEDs** circuit to your local **SmartMall Analytics** Flask backend, or run **Hardware Simulation Mode** when physical hardware is disconnected.

---

## 1. Laptop Network & Firewall Setup (Windows)

The ESP32 on Wi-Fi **cannot** reach `127.0.0.1` or `localhost`—it must connect to your laptop's local Wi-Fi IPv4 address.

- **Detected Laptop Wi-Fi IPv4:** `192.168.1.7` (check anytime with `ipconfig` under `Wireless LAN adapter Wi-Fi`).
- **Flask Server Binding:** [app.py](file:///C:/Users/OJAS%20TOKE/.gemini/antigravity/scratch/smart-mall-monitoring/app.py) listens on `0.0.0.0:5000`, so both `http://127.0.0.1:5000` (on your laptop) and `http://192.168.1.7:5000` (from the ESP32 on the same Wi-Fi network) work simultaneously.
- **Windows Firewall (if ESP32 gets connection timeout):** Allow inbound TCP port `5000` on your Private Wi-Fi profile by running PowerShell as Administrator:
  ```powershell
  New-NetFirewallRule -DisplayName "SmartMall Flask 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow -Profile Private
  ```

---

## 2. Flashing the ESP32 (`esp32_firmware.ino`)

1. Open **Arduino IDE** (2.x recommended).
2. Install the ESP32 board package:
   - Go to **File → Preferences → Additional Boards Manager URLs** and add:
     `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
   - Go to **Tools → Board → Boards Manager**, search **`esp32`**, and install **esp32 by Espressif Systems**.
3. Open `esp32_firmware.ino` from the project folder.
4. Edit lines 23–27:
   ```cpp
   const char* WIFI_SSID     = "YOUR_WIFI_SSID";
   const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
   const char* SERVER_HOST   = "192.168.1.7"; // Match your laptop IPv4
   const int   SERVER_PORT   = 5000;
   ```
5. Select your board (e.g. **ESP32 Dev Module**) and COM port under **Tools**.
6. Click **Upload**, then open **Serial Monitor** (`115200` baud) to confirm Wi-Fi connection and `HTTP 201` responses.

---

## 3. Using Hardware Simulation Mode (No ESP32 Required)

- By default, **Hardware Simulation Mode** is active and clearly badged **`SIMULATED`** on the Dashboard under **IoT Hardware Monitoring**.
- Click **Simulate Sensor Reading** to generate a simulated HC-SR04 reading (`20–185 cm`), test debounce & entrance counting, and verify Green/Red LED transitions against the configurable **Occupancy Threshold**.
- **Automatic Hardware Takeover:** As soon as a real ESP32 sends an HTTP `POST` to `/api/hardware/sensor-data`, the backend automatically disables simulation mode and switches the badge to **`LIVE HARDWARE`**.
- **Offline Detection:** If a real ESP32 stops sending readings for more than `20` seconds, the dashboard automatically marks it **`Offline`**.

---

## 4. IoT Hardware REST API Documentation

### `POST /api/hardware/sensor-data`
Receives ultrasonic readings and presence events from the ESP32 (or hardware simulator).

**Request JSON:**
```json
{
  "device_id": "ESP32-GATE-01",
  "distance_cm": 48.5,
  "presence_detected": true,
  "timestamp": "12450",
  "device_status": "Online"
}
```

**Response JSON (`201 Created`):**
```json
{
  "accepted": true,
  "counted_event": true,
  "led_state": "GREEN",
  "occupancy_threshold": 10,
  "detection_range_cm": 80,
  "debounce_seconds": 3,
  "entrance_events_count": 1,
  "source_mode": "HARDWARE"
}
```

### `GET /api/hardware/status`
Returns the latest ESP32 connection status (`Online` / `Offline` / `Simulated`), distance, presence, LED state, total entrance events, active thresholds, simulation mode flag, and detected laptop `server_ipv4`.

### `GET /api/hardware/history?limit=20`
Returns recent `HardwareSensorReading` records (`distance_cm`, `presence_detected`, `counted_event`, `led_state`, `source_mode`, `recorded_at`).

### `POST /api/hardware/config`
Updates `occupancy_threshold`, `detection_range_cm`, and `debounce_seconds` from the admin dashboard and recalculates `led_state`.

### `POST /api/hardware/simulation-mode` & `POST /api/hardware/simulate-tick` & `POST /api/hardware/reset-counter`
- Toggles simulation mode (`{"enabled": true|false}`), generates one clearly labeled `SIMULATED` sensor reading when real hardware is offline, or resets the entrance counter to `0`.
