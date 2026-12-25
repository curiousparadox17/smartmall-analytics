from collections import defaultdict
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import func

from database.db import db
from database.models import Alert, CrowdRecord, EntryExitRecord, MallZone, SystemSetting
from database.seed import get_setting, get_thresholds
from ai.staff_optimizer import StaffOptimizer
from services.demo_simulator import DemoSimulator
from services.alert_engine import AlertEngine

dashboard_bp = Blueprint("dashboard", __name__)


def _build_footfall_series(range_key):
    now = datetime.now()
    if range_key == "1h":
        cutoff = now - timedelta(hours=1)
        bucket_fmt = "%H:%M"
    elif range_key == "7d":
        cutoff = now - timedelta(days=7)
        bucket_fmt = "%b %d"
    elif range_key == "30d":
        cutoff = now - timedelta(days=30)
        bucket_fmt = "%b %d"
    else:  # "today"
        cutoff = now.replace(hour=0, minute=0, second=0, microsecond=0)
        bucket_fmt = "%H:00"

    crowd_rows = (
        db.session.query(
            CrowdRecord.zone_id, CrowdRecord.occupancy_count, CrowdRecord.recorded_at
        )
        .filter(CrowdRecord.recorded_at >= cutoff)
        .order_by(CrowdRecord.recorded_at.asc())
        .all()
    )
    ee_rows = (
        db.session.query(
            EntryExitRecord.entries, EntryExitRecord.exits, EntryExitRecord.recorded_at
        )
        .filter(EntryExitRecord.recorded_at >= cutoff)
        .order_by(EntryExitRecord.recorded_at.asc())
        .all()
    )

    occ_buckets = defaultdict(lambda: defaultdict(int))
    for zone_id, occupancy_count, recorded_at in crowd_rows:
        b = recorded_at.strftime(bucket_fmt)
        # Keep latest occupancy per zone within each bucket so sums represent mall-wide occupancy
        occ_buckets[b][zone_id] = occupancy_count

    ee_buckets = defaultdict(lambda: {"entries": 0, "exits": 0})
    for entries, exits, recorded_at in ee_rows:
        b = recorded_at.strftime(bucket_fmt)
        ee_buckets[b]["entries"] += entries
        ee_buckets[b]["exits"] += exits

    labels = sorted(set(list(occ_buckets.keys()) + list(ee_buckets.keys())))
    if range_key == "today" and not labels:
        # Fallback to last 12 hours if day just started
        cutoff = now - timedelta(hours=12)
        crowd_rows = (
            db.session.query(
                CrowdRecord.zone_id, CrowdRecord.occupancy_count, CrowdRecord.recorded_at
            )
            .filter(CrowdRecord.recorded_at >= cutoff)
            .all()
        )
        for zone_id, occupancy_count, recorded_at in crowd_rows:
            b = recorded_at.strftime("%H:00")
            occ_buckets[b][zone_id] = occupancy_count
        labels = sorted(occ_buckets.keys())

    occupancy_series = [sum(occ_buckets[lbl].values()) for lbl in labels]
    entries_series = [ee_buckets[lbl]["entries"] for lbl in labels]
    exits_series = [ee_buckets[lbl]["exits"] for lbl in labels]

    return {
        "range": range_key,
        "labels": labels,
        "occupancy": occupancy_series,
        "entries": entries_series,
        "exits": exits_series,
    }


@dashboard_bp.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    range_key = request.args.get("range", "today")
    thresholds = get_thresholds()
    zones = MallZone.query.order_by(MallZone.id).all()

    total_customers = sum(z.current_occupancy for z in zones)
    total_capacity = sum(z.max_capacity for z in zones) or 1
    crowded_zones = [
        z for z in zones if z.occupancy_pct >= thresholds["high"]
    ]

    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start = today_start - timedelta(days=1)

    today_sums = (
        db.session.query(
            func.coalesce(func.sum(EntryExitRecord.entries), 0),
            func.coalesce(func.sum(EntryExitRecord.exits), 0),
        )
        .filter(EntryExitRecord.recorded_at >= today_start)
        .first()
    )
    yest_sums = (
        db.session.query(
            func.coalesce(func.sum(EntryExitRecord.entries), 0),
            func.coalesce(func.sum(EntryExitRecord.exits), 0),
        )
        .filter(
            EntryExitRecord.recorded_at >= yesterday_start,
            EntryExitRecord.recorded_at < today_start,
        )
        .first()
    )

    entries_today = int(today_sums[0] or 0)
    exits_today = int(today_sums[1] or 0)
    entries_yest = int(yest_sums[0] or 0)
    exits_yest = int(yest_sums[1] or 0)

    # Fallback if right after midnight with 0 entries today
    if entries_today == 0:
        recent_sums = (
            db.session.query(
                func.coalesce(func.sum(EntryExitRecord.entries), 0),
                func.coalesce(func.sum(EntryExitRecord.exits), 0),
            )
            .filter(EntryExitRecord.recorded_at >= datetime.now() - timedelta(hours=12))
            .first()
        )
        entries_today = int(recent_sums[0] or 0)
        exits_today = int(recent_sums[1] or 0)

    def _pct_diff(curr, prev):
        if prev <= 0:
            return 0.0
        return round(((curr - prev) / prev) * 100, 1)

    prev_occ_records = (
        db.session.query(CrowdRecord.occupancy_count)
        .filter(CrowdRecord.recorded_at < datetime.now() - timedelta(hours=1))
        .order_by(CrowdRecord.recorded_at.desc())
        .limit(len(zones) or 1)
        .all()
    )
    prev_total_customers = sum(r[0] for r in prev_occ_records) if prev_occ_records else total_customers

    zone_list = [
        z.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"])
        for z in zones
    ]

    recent_alerts = [
        a.to_dict()
        for a in Alert.query.order_by(Alert.created_at.desc()).limit(6).all()
    ]
    unread_alerts = Alert.query.filter_by(is_read=False).count()

    staff_summary = StaffOptimizer.compute_recommendations()

    return jsonify({
        "mall_name": get_setting("mall_name", "SmartMall Analytics"),
        "operation_mode": get_setting("operation_mode", "DEMO"),
        "kpis": {
            "total_customers_inside": total_customers,
            "customers_change_pct": _pct_diff(total_customers, prev_total_customers),
            "overall_occupancy_pct": round((total_customers / total_capacity) * 100, 1),
            "total_entries_today": entries_today,
            "entries_change_pct": _pct_diff(entries_today, entries_yest),
            "total_exits_today": exits_today,
            "exits_change_pct": _pct_diff(exits_today, exits_yest),
            "crowded_zones_count": len(crowded_zones),
            "total_zones_count": len(zones),
        },
        "footfall_chart": _build_footfall_series(range_key),
        "zones": zone_list,
        "recent_alerts": recent_alerts,
        "unread_alerts": unread_alerts,
        "staff_summary": {
            "total_available": staff_summary["total_available_staff"],
            "currently_deployed": staff_summary["total_deployed_staff"],
            "staff_required": staff_summary["total_recommended_staff"],
            "staff_shortage": staff_summary["additional_staff_required"],
            "shortage_zones": staff_summary["shortage_zones"],
            "top_recommendations": [
                r for r in staff_summary["recommendations"] if r["delta"] != 0
            ][:4],
        },
    })


@dashboard_bp.route("/api/system/status", methods=["GET"])
def system_status():
    return jsonify({
        "mall_name": get_setting("mall_name", "SmartMall Analytics"),
        "operation_mode": get_setting("operation_mode", "DEMO"),
        "unread_alerts": Alert.query.filter_by(is_read=False).count(),
        "demo_auto_simulate": get_setting("demo_auto_simulate", "true") == "true",
        "server_time": datetime.now().isoformat(),
    })


@dashboard_bp.route("/api/system/mode", methods=["POST"])
def switch_mode():
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "DEMO").upper()
    if mode not in ("DEMO", "LIVE_CAMERA"):
        return jsonify({"error": "Invalid mode. Must be DEMO or LIVE_CAMERA."}), 400

    setting = SystemSetting.query.filter_by(key="operation_mode").first()
    if not setting:
        setting = SystemSetting(key="operation_mode", value=mode)
        db.session.add(setting)
    else:
        setting.value = mode
    db.session.commit()

    AlertEngine.create_alert(
        title=f"Switched to {mode.replace('_', ' ')}",
        description=f"System operation mode changed to {mode}.",
        zone_name="Mall Wide",
        priority="LOW",
        category="System",
        cooldown_minutes=0,
    )
    return jsonify({"operation_mode": mode})


@dashboard_bp.route("/api/demo/tick", methods=["POST"])
def trigger_demo_tick():
    force = bool((request.get_json(silent=True) or {}).get("force", False))
    result = DemoSimulator.step(force=force)
    return jsonify(result)
