# Hardware Wiring Guide — ESP32 + HC-SR04 + Status LEDs

## Components Required

1. **ESP32 Development Board** (3.3V GPIO logic)
2. **HC-SR04 Ultrasonic Distance Sensor** (5V powered)
3. **1× Red LED** (High Occupancy indicator)
4. **1× Green LED** (Normal Occupancy indicator)
5. **Resistors:**
   - **1× 1 kΩ** resistor (voltage divider top leg)
   - **1× 2 kΩ** resistor (or two 1 kΩ in series, voltage divider bottom leg)
   - **2× 220 Ω** resistors (current-limiting for Red & Green LEDs)
6. **Breadboard & Jumper Wires**

---

## Electrical Safety Warning (5V Echo → 3.3V ESP32)

> **CRITICAL:** The HC-SR04 operates at **5V** (`VCC`) and outputs a **5V** pulse on its **`ECHO`** pin.
> ESP32 GPIO pins are **3.3V logic** and are **NOT 5V-tolerant**.
> **NEVER connect HC-SR04 `ECHO` directly to an ESP32 GPIO pin.** Always step it down using the resistor voltage divider (or a 5V-to-3.3V logic level shifter) below.

### Voltage Divider Calculation
$$V_{\text{out}} = V_{\text{in}} \times \frac{R_2}{R_1 + R_2} = 5\text{V} \times \frac{2\text{ k}\Omega}{1\text{ k}\Omega + 2\text{ k}\Omega} = 3.33\text{V}$$

```text
HC-SR04 ECHO (5V) ────[ 1 kΩ ]────┬────▶ ESP32 GPIO 18 (Safe ~3.3V)
                                  │
                              [ 2 kΩ ]
                                  │
                                 GND
```

*(If you do not have a 2 kΩ resistor, connect two 1 kΩ resistors in series for R2, or use a 1 kΩ + 2.2 kΩ divider which gives 3.4V — or a bidirectional logic level shifter.)*

---

## Complete Pinout Connection Table

| Component Pin | Connection | Notes |
| :--- | :--- | :--- |
| **HC-SR04 `VCC`** | **ESP32 `5V` / `VIN`** | Requires 5V supply when USB-powered |
| **HC-SR04 `GND`** | **Breadboard `GND` rail → ESP32 `GND`** | Common ground required |
| **HC-SR04 `TRIG`** | **ESP32 `GPIO 5`** | 3.3V output from ESP32 safely triggers HC-SR04 |
| **HC-SR04 `ECHO`** | **1 kΩ → `GPIO 18` → 2 kΩ → `GND`** | **Voltage divider mandatory (5V → 3.3V)** |
| **Green LED Anode (`+`, longer leg)** | **220 Ω resistor → ESP32 `GPIO 19`** | ON when occupancy ≤ threshold |
| **Green LED Cathode (`-`, shorter leg)** | **Breadboard `GND` rail** | Common ground |
| **Red LED Anode (`+`, longer leg)** | **220 Ω resistor → ESP32 `GPIO 21`** | ON when occupancy > threshold |
| **Red LED Cathode (`-`, shorter leg)** | **Breadboard `GND` rail** | Common ground |

---

## Breadboard Verification Checklist Before Powering On

1. Confirm **Common Ground (`GND`)** connects ESP32 `GND`, HC-SR04 `GND`, voltage divider bottom resistor, and both LED cathodes.
2. Confirm `ECHO` goes through the **1 kΩ / 2 kΩ voltage divider** before touching `GPIO 18`.
3. Confirm both LEDs have **220 Ω** series resistors and correct polarity (long leg `+` toward resistor/GPIO, flat-edge short leg `-` toward `GND`).
