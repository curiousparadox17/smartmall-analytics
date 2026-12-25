from flask import Blueprint, jsonify, request
from database.db import db
from database.models import SystemSetting, MallZone, CameraInfo
from services.alert_engine import AlertEngine

settings_bp = Blueprint("settings", __name__)


@settings_bp.route("/api/settings", methods=["GET"])
def get_settings():
    settings = {s.key: s.value for s in SystemSetting.query.all()}
    zones = [
        {"id": z.id, "name": z.name, "max_capacity": z.max_capacity, "min_staff": z.min_staff}
        for z in MallZone.query.order_by(MallZone.id).all()
    ]
    cameras = [c.to_dict() for c in CameraInfo.query.order_by(CameraInfo.id).all()]
    return jsonify({
        "settings": settings,
        "zones": zones,
        "cameras": cameras,
    })


@settings_bp.route("/api/settings", methods=["PUT"])
def update_settings():
    data = request.get_json(silent=True) or {}
    settings_payload = data.get("settings", {})

    # Validate numeric thresholds if provided
    try:
        mod = int(settings_payload.get("moderate_threshold", 50))
        high = int(settings_payload.get("high_threshold", 70))
        crit = int(settings_payload.get("critical_threshold", 90))
        q_wait = float(settings_payload.get("queue_wait_threshold", 10.0))
        s_ratio = int(settings_payload.get("staff_ratio", 25))
    except (TypeError, ValueError):
        return jsonify({"error": "Thresholds and ratios must be valid numbers."}), 400

    if not (0 < mod < high < crit <= 100):
        return jsonify({"error": "Thresholds must satisfy 0 < Moderate < High < Critical <= 100."}), 400
    if q_wait <= 0 or s_ratio < 5:
        return jsonify({"error": "Queue threshold must be > 0 and staff ratio >= 5."}), 400

    allowed_keys = {
        "mall_name",
        "operation_mode",
        "moderate_threshold",
        "high_threshold",
        "critical_threshold",
        "queue_wait_threshold",
        "staff_ratio",
        "camera_default_source",
        "demo_auto_simulate",
    }
    for key, val in settings_payload.items():
        if key not in allowed_keys:
            continue
        setting = SystemSetting.query.filter_by(key=key).first()
        if setting:
            setting.value = str(val).strip()
        else:
            db.session.add(SystemSetting(key=key, value=str(val).strip()))

    # Optional zone capacity updates
    for z_upd in data.get("zones", []):
        z = db.session.get(MallZone, z_upd.get("id"))
        if z:
            cap = int(z_upd.get("max_capacity", z.max_capacity))
            min_s = int(z_upd.get("min_staff", z.min_staff))
            if cap > 0:
                z.max_capacity = cap
                z.current_occupancy = min(z.current_occupancy, cap)
            if min_s >= 0:
                z.min_staff = min_s

    # Optional camera config updates
    for c_upd in data.get("cameras", []):
        cam = db.session.get(CameraInfo, c_upd.get("id"))
        if cam:
            if "stream_source" in c_upd:
                cam.stream_source = str(c_upd["stream_source"]).strip()
            if "status" in c_upd:
                cam.status = str(c_upd["status"]).strip()

    db.session.commit()
    AlertEngine.evaluate_all()
    return jsonify({"saved": True, "settings": {s.key: s.value for s in SystemSetting.query.all()}})
