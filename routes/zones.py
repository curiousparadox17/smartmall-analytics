from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request

from database.db import db
from database.models import MallZone, CrowdRecord
from database.seed import get_thresholds
from services.alert_engine import AlertEngine

zones_bp = Blueprint("zones", __name__)


@zones_bp.route("/api/zones", methods=["GET"])
def list_zones():
    thresholds = get_thresholds()
    floor_filter = request.args.get("floor", "all")
    status_filter = request.args.get("status", "all")
    search = request.args.get("search", "").strip().lower()

    zones = MallZone.query.order_by(MallZone.floor.asc(), MallZone.id.asc()).all()
    results = []
    for z in zones:
        zd = z.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"])
        if floor_filter != "all":
            try:
                if int(floor_filter) != z.floor:
                    continue
            except ValueError:
                pass
        if status_filter != "all" and zd["status"].lower() != status_filter.lower():
            continue
        if search and search not in z.name.lower() and search not in z.zone_code.lower():
            continue
        results.append(zd)

    return jsonify({"zones": results, "total": len(results)})


@zones_bp.route("/api/zones", methods=["POST"])
def create_zone():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Zone name is required."}), 400
    if MallZone.query.filter(MallZone.name.ilike(name)).first():
        return jsonify({"error": f"Zone '{name}' already exists."}), 409

    try:
        floor = int(data.get("floor", 0))
        max_capacity = int(data.get("max_capacity", 150))
        current_occupancy = int(data.get("current_occupancy", 0))
        assigned_staff = int(data.get("assigned_staff", 2))
        min_staff = int(data.get("min_staff", 2))
    except (TypeError, ValueError):
        return jsonify({"error": "Numeric fields must be valid integers."}), 400

    if max_capacity <= 0:
        return jsonify({"error": "Maximum capacity must be greater than 0."}), 400
    if current_occupancy < 0 or current_occupancy > max_capacity:
        return jsonify({"error": "Current occupancy must be between 0 and max capacity."}), 400
    if assigned_staff < 0 or min_staff < 0:
        return jsonify({"error": "Staff counts cannot be negative."}), 400

    next_num = (MallZone.query.count() + 101)
    zone_code = (data.get("zone_code") or f"ZN-{next_num}").strip().upper()
    if MallZone.query.filter_by(zone_code=zone_code).first():
        zone_code = f"ZN-{next_num + 100}"

    count = MallZone.query.count()
    zone = MallZone(
        zone_code=zone_code,
        name=name,
        floor=floor,
        max_capacity=max_capacity,
        current_occupancy=current_occupancy,
        assigned_staff=assigned_staff,
        min_staff=min_staff,
        category=(data.get("category") or "Retail").strip(),
        floor_x=count % 3,
        floor_y=count // 3,
    )
    db.session.add(zone)
    db.session.commit()

    db.session.add(
        CrowdRecord(
            zone_id=zone.id,
            occupancy_count=zone.current_occupancy,
            occupancy_pct=zone.occupancy_pct,
            source="manual",
        )
    )
    db.session.commit()
    AlertEngine.evaluate_all()

    thresholds = get_thresholds()
    return jsonify(zone.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"])), 201


@zones_bp.route("/api/zones/<int:zone_id>", methods=["PUT"])
def update_zone(zone_id):
    zone = db.session.get(MallZone, zone_id)
    if not zone:
        return jsonify({"error": "Zone not found."}), 404

    data = request.get_json(silent=True) or {}
    if "name" in data:
        new_name = (data["name"] or "").strip()
        if not new_name:
            return jsonify({"error": "Zone name cannot be empty."}), 400
        dup = MallZone.query.filter(MallZone.name.ilike(new_name), MallZone.id != zone_id).first()
        if dup:
            return jsonify({"error": f"Another zone named '{new_name}' already exists."}), 409
        zone.name = new_name

    try:
        if "floor" in data:
            zone.floor = int(data["floor"])
        if "max_capacity" in data:
            cap = int(data["max_capacity"])
            if cap <= 0:
                return jsonify({"error": "Max capacity must be greater than 0."}), 400
            zone.max_capacity = cap
        if "current_occupancy" in data:
            occ = int(data["current_occupancy"])
            if occ < 0:
                return jsonify({"error": "Occupancy cannot be negative."}), 400
            zone.current_occupancy = min(occ, zone.max_capacity)
        if "assigned_staff" in data:
            staff = int(data["assigned_staff"])
            if staff < 0:
                return jsonify({"error": "Assigned staff cannot be negative."}), 400
            zone.assigned_staff = staff
        if "min_staff" in data:
            zone.min_staff = max(0, int(data["min_staff"]))
        if "category" in data and data["category"]:
            zone.category = str(data["category"]).strip()
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid numeric input."}), 400

    zone.updated_at = datetime.now()
    db.session.commit()
    AlertEngine.evaluate_all()

    thresholds = get_thresholds()
    return jsonify(zone.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"]))


@zones_bp.route("/api/zones/<int:zone_id>", methods=["DELETE"])
def delete_zone(zone_id):
    zone = db.session.get(MallZone, zone_id)
    if not zone:
        return jsonify({"error": "Zone not found."}), 404
    db.session.delete(zone)
    db.session.commit()
    return jsonify({"deleted": True, "id": zone_id})


@zones_bp.route("/api/zones/<int:zone_id>/details", methods=["GET"])
def zone_details(zone_id):
    zone = db.session.get(MallZone, zone_id)
    if not zone:
        return jsonify({"error": "Zone not found."}), 404

    thresholds = get_thresholds()
    cutoff = datetime.now() - timedelta(days=1)
    records = (
        CrowdRecord.query.filter(
            CrowdRecord.zone_id == zone.id,
            CrowdRecord.recorded_at >= cutoff,
        )
        .order_by(CrowdRecord.recorded_at.asc())
        .all()
    )

    labels = [r.recorded_at.strftime("%H:%M") for r in records[-24:]]
    values = [r.occupancy_count for r in records[-24:]]
    avg_occ = round(sum(values) / max(1, len(values)), 1) if values else zone.current_occupancy
    peak_occ = max(values) if values else zone.current_occupancy

    return jsonify({
        "zone": zone.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"]),
        "stats": {
            "avg_occupancy_24h": avg_occ,
            "peak_occupancy_24h": peak_occ,
            "records_count": len(records),
        },
        "trend": {"labels": labels, "values": values},
    })
