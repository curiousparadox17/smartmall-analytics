import random
import socket
from datetime import datetime
from flask import Blueprint, jsonify, request

from database.db import db
from database.models import (
    EntryExitRecord,
    HardwareDevice,
    HardwareSensorReading,
    MallZone,
    SystemSetting,
)
from database.seed import get_setting, get_setting_int
from services.alert_engine import AlertEngine

hardware_bp = Blueprint("hardware", __name__)


def _get_local_ipv4():
    """Detect the laptop's active LAN IPv4 address for ESP32 endpoint hints."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def _set_setting(key, value):
    row = SystemSetting.query.filter_by(key=key).first()
    if row:
        row.value = str(value)
    else:
        db.session.add(SystemSetting(key=key, value=str(value)))


def _get_or_create_device(device_id="ESP32-GATE-01"):
    device = HardwareDevice.query.filter_by(device_id=device_id).first()
    if device:
        return device
    main_zone = MallZone.query.filter_by(name="Main Entrance").first() or MallZone.query.first()
    threshold = get_setting_int("hardware_occupancy_threshold", 10)
    device = HardwareDevice(
        device_id=device_id,
        name=f"Entrance Ultrasonic Sensor ({device_id})",
        zone_id=main_zone.id if main_zone else None,
        device_status="Offline",
        source_mode="SIMULATED",
        occupancy_threshold=threshold,
        entrance_events_count=0,
        led_state="GREEN",
    )
    db.session.add(device)
    db.session.flush()
    return device


def _refresh_offline_state(device):
    """Mark real ESP32 device Offline if heartbeat exceeds configured timeout."""
    if not device:
        return
    timeout_sec = max(5, get_setting_int("hardware_offline_timeout_seconds", 20))
    if device.source_mode == "HARDWARE" and device.last_seen_at is not None:
        elapsed = (datetime.now() - device.last_seen_at).total_seconds()
        if elapsed > timeout_sec and device.device_status != "Offline":
            device.device_status = "Offline"
            db.session.commit()


def _process_reading(
    device_id,
    distance_cm,
    presence_detected=None,
    device_timestamp=None,
    device_status="Online",
    is_simulated=False,
):
    now = datetime.now()
    detection_range = max(5, get_setting_int("hardware_detection_range_cm", 80))
    debounce_seconds = max(1, get_setting_int("hardware_debounce_seconds", 3))
    threshold = max(1, get_setting_int("hardware_occupancy_threshold", 10))

    if presence_detected is None:
        presence_detected = distance_cm <= detection_range
    else:
        presence_detected = bool(presence_detected)

    device = _get_or_create_device(device_id)
    device.occupancy_threshold = threshold
    device.last_distance_cm = round(float(distance_cm), 1)
    device.presence_detected = presence_detected
    device.last_seen_at = now
    device.updated_at = now

    if is_simulated:
        device.source_mode = "SIMULATED"
        device.device_status = "Simulated"
    else:
        # Automatically switch from simulation mode when real ESP32 connects
        _set_setting("hardware_simulation_mode", "false")
        device.source_mode = "HARDWARE"
        device.device_status = str(device_status or "Online")

    # Server-side debounce to prevent double-counting the same person
    counted_event = False
    if presence_detected:
        if (
            device.last_event_at is None
            or (now - device.last_event_at).total_seconds() >= debounce_seconds
        ):
            counted_event = True
            device.last_event_at = now
            device.entrance_events_count += 1

            zone = db.session.get(MallZone, device.zone_id) if device.zone_id else None
            if zone:
                zone.current_occupancy = min(zone.max_capacity, zone.current_occupancy + 1)
                zone.updated_at = now
                db.session.add(
                    EntryExitRecord(
                        zone_id=zone.id,
                        entries=1,
                        exits=0,
                        source="iot_simulated" if is_simulated else "iot_hardware",
                        recorded_at=now,
                    )
                )

    exceeded = device.entrance_events_count > threshold
    led_state = "RED" if exceeded else "GREEN"
    device.led_state = led_state

    source_mode = "SIMULATED" if is_simulated else "HARDWARE"
    reading = HardwareSensorReading(
        device_id=device.device_id,
        distance_cm=round(float(distance_cm), 1),
        presence_detected=presence_detected,
        counted_event=counted_event,
        led_state=led_state,
        source_mode=source_mode,
        device_status=device.device_status,
        device_timestamp=str(device_timestamp) if device_timestamp is not None else None,
        recorded_at=now,
    )
    db.session.add(reading)
    db.session.commit()

    if exceeded:
        AlertEngine.create_alert(
            title="IoT Occupancy Threshold Exceeded",
            description=(
                f"{device.device_id} recorded {device.entrance_events_count} entrance events "
                f"(threshold: {threshold}). Red LED active."
            ),
            zone_name=device.zone.name if device.zone else "Main Entrance",
            priority="HIGH",
            category="Hardware",
            cooldown_minutes=10,
        )

    return {
        "accepted": True,
        "device": device.to_dict(),
        "reading": reading.to_dict(),
        "counted_event": counted_event,
        "led_state": led_state,
        "occupancy_threshold": threshold,
        "detection_range_cm": detection_range,
        "debounce_seconds": debounce_seconds,
        "entrance_events_count": device.entrance_events_count,
        "source_mode": source_mode,
    }


@hardware_bp.route("/api/hardware/sensor-data", methods=["POST"])
def receive_sensor_data():
    data = request.get_json(silent=True) or {}
    device_id = str(data.get("device_id") or "").strip()
    if not device_id:
        return jsonify({"error": "device_id is required."}), 400

    raw_dist = data.get("distance_cm", data.get("distance"))
    if raw_dist is None:
        return jsonify({"error": "distance_cm is required."}), 400

    try:
        distance_cm = float(raw_dist)
    except (TypeError, ValueError):
        return jsonify({"error": "distance_cm must be a valid number."}), 400

    if distance_cm < 0 or distance_cm > 500:
        return jsonify({"error": "distance_cm must be between 0 and 500 cm."}), 400

    presence = data.get("presence_detected")
    if presence is not None and not isinstance(presence, bool):
        if isinstance(presence, str):
            presence = presence.strip().lower() in ("true", "1", "yes")
        else:
            presence = bool(presence)

    is_simulated = bool(data.get("is_simulated", False))
    device_status = str(data.get("device_status") or "Online").strip()
    device_ts = data.get("timestamp")

    result = _process_reading(
        device_id=device_id,
        distance_cm=distance_cm,
        presence_detected=presence,
        device_timestamp=device_ts,
        device_status=device_status,
        is_simulated=is_simulated,
    )
    return jsonify(result), 201


@hardware_bp.route("/api/hardware/status", methods=["GET"])
def get_hardware_status():
    device = HardwareDevice.query.order_by(HardwareDevice.id).first()
    if not device:
        device = _get_or_create_device()
        db.session.commit()

    _refresh_offline_state(device)

    sim_enabled = get_setting("hardware_simulation_mode", "true") == "true"
    threshold = max(1, get_setting_int("hardware_occupancy_threshold", device.occupancy_threshold))
    detection_range = max(5, get_setting_int("hardware_detection_range_cm", 80))
    debounce_sec = max(1, get_setting_int("hardware_debounce_seconds", 3))
    offline_timeout = max(5, get_setting_int("hardware_offline_timeout_seconds", 20))

    # Sync LED & threshold reflection
    device.occupancy_threshold = threshold
    device.led_state = "RED" if device.entrance_events_count > threshold else "GREEN"

    hardware_connected = device.source_mode == "HARDWARE" and device.device_status == "Online"
    is_simulated = device.source_mode == "SIMULATED" or (sim_enabled and not hardware_connected)

    if hardware_connected:
        comm_status = f"Live ESP32 Connected ({device.device_id})"
    elif device.source_mode == "HARDWARE" and device.device_status == "Offline":
        comm_status = f"ESP32 Disconnected / Offline (no heartbeat in >{offline_timeout}s)"
    elif sim_enabled:
        comm_status = "Hardware Simulation Mode Active (SIMULATED DATA)"
    else:
        comm_status = "Waiting for ESP32 Connection"

    return jsonify({
        "device": device.to_dict(),
        "hardware_connected": hardware_connected,
        "is_simulated": is_simulated,
        "simulation_mode": sim_enabled,
        "communication_status": comm_status,
        "occupancy_threshold": threshold,
        "detection_range_cm": detection_range,
        "debounce_seconds": debounce_sec,
        "offline_timeout_seconds": offline_timeout,
        "server_ipv4": _get_local_ipv4(),
    })


@hardware_bp.route("/api/hardware/history", methods=["GET"])
def get_hardware_history():
    limit = min(100, max(1, request.args.get("limit", 20, type=int)))
    device_id = request.args.get("device_id")

    q = HardwareSensorReading.query
    if device_id:
        q = q.filter(HardwareSensorReading.device_id == device_id)

    rows = q.order_by(HardwareSensorReading.recorded_at.desc()).limit(limit).all()
    return jsonify({
        "readings": [r.to_dict() for r in rows],
        "count": len(rows),
    })


@hardware_bp.route("/api/hardware/config", methods=["POST"])
def update_hardware_config():
    data = request.get_json(silent=True) or {}
    try:
        threshold = int(data.get("occupancy_threshold", get_setting_int("hardware_occupancy_threshold", 10)))
        detection_range = int(data.get("detection_range_cm", get_setting_int("hardware_detection_range_cm", 80)))
        debounce_sec = int(data.get("debounce_seconds", get_setting_int("hardware_debounce_seconds", 3)))
    except (TypeError, ValueError):
        return jsonify({"error": "Configuration values must be valid integers."}), 400

    if threshold < 1 or threshold > 10000:
        return jsonify({"error": "Occupancy threshold must be between 1 and 10000."}), 400
    if detection_range < 5 or detection_range > 400:
        return jsonify({"error": "Detection range must be between 5 and 400 cm."}), 400
    if debounce_sec < 1 or debounce_sec > 60:
        return jsonify({"error": "Debounce seconds must be between 1 and 60."}), 400

    _set_setting("hardware_occupancy_threshold", threshold)
    _set_setting("hardware_detection_range_cm", detection_range)
    _set_setting("hardware_debounce_seconds", debounce_sec)

    device = HardwareDevice.query.order_by(HardwareDevice.id).first()
    if device:
        device.occupancy_threshold = threshold
        device.led_state = "RED" if device.entrance_events_count > threshold else "GREEN"
    db.session.commit()

    return get_hardware_status()


@hardware_bp.route("/api/hardware/simulation-mode", methods=["POST"])
def toggle_simulation_mode():
    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled", True))
    device = HardwareDevice.query.order_by(HardwareDevice.id).first()

    if device:
        _refresh_offline_state(device)
        if enabled and device.source_mode == "HARDWARE" and device.device_status == "Online":
            return jsonify({
                "error": "Real ESP32 hardware is currently online. Disconnect hardware or wait for offline timeout before switching to simulation."
            }), 409

    _set_setting("hardware_simulation_mode", "true" if enabled else "false")
    if device:
        if enabled:
            device.source_mode = "SIMULATED"
            device.device_status = "Simulated"
        elif device.source_mode == "SIMULATED":
            device.device_status = "Offline"
    db.session.commit()

    return get_hardware_status()


@hardware_bp.route("/api/hardware/simulate-tick", methods=["POST"])
def simulate_hardware_tick():
    device = HardwareDevice.query.order_by(HardwareDevice.id).first()
    if device:
        _refresh_offline_state(device)
        if device.source_mode == "HARDWARE" and device.device_status == "Online":
            return jsonify({
                "skipped": True,
                "reason": "Real ESP32 hardware is currently connected and streaming live readings.",
            })

    if get_setting("hardware_simulation_mode", "true") != "true":
        return jsonify({
            "skipped": True,
            "reason": "Hardware simulation mode is disabled.",
        })

    detection_range = max(5, get_setting_int("hardware_detection_range_cm", 80))
    # Generate realistic entrance detection ~55% of simulated ticks
    if random.random() < 0.55:
        distance_cm = round(random.uniform(18.0, max(25.0, detection_range - 5.0)), 1)
    else:
        distance_cm = round(random.uniform(detection_range + 15.0, 185.0), 1)

    res = _process_reading(
        device_id=device.device_id if device else "ESP32-GATE-01",
        distance_cm=distance_cm,
        presence_detected=(distance_cm <= detection_range),
        device_timestamp=datetime.now().isoformat(),
        device_status="Simulated",
        is_simulated=True,
    )
    return jsonify(res), 201


@hardware_bp.route("/api/hardware/reset-counter", methods=["POST"])
def reset_hardware_counter():
    device = HardwareDevice.query.order_by(HardwareDevice.id).first()
    if device:
        device.entrance_events_count = 0
        device.led_state = "GREEN"
        device.last_event_at = None
        db.session.commit()
    return get_hardware_status()
