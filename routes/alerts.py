from flask import Blueprint, jsonify, request
from database.db import db
from database.models import Alert, MallZone
from services.alert_engine import AlertEngine

alerts_bp = Blueprint("alerts", __name__)


@alerts_bp.route("/api/alerts", methods=["GET"])
def list_alerts():
    priority = request.args.get("priority", "all")
    zone = request.args.get("zone", "all")
    status = request.args.get("status", "all")  # all | unread | resolved
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(50, max(5, request.args.get("per_page", 20, type=int)))

    q = Alert.query
    if priority != "all":
        q = q.filter(Alert.priority == priority.upper())
    if zone != "all":
        q = q.filter(Alert.zone_name == zone)
    if status == "unread":
        q = q.filter(Alert.is_read.is_(False))
    elif status == "resolved":
        q = q.filter(Alert.is_resolved.is_(True))

    pagination = q.order_by(Alert.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    alerts = [a.to_dict() for a in pagination.items]
    zone_names = sorted(
        {name for (name,) in db.session.query(MallZone.name).all()} | {"Mall Wide"}
    )
    unread_count = Alert.query.filter_by(is_read=False).count()
    high_count = Alert.query.filter_by(priority="HIGH", is_resolved=False).count()

    return jsonify({
        "alerts": alerts,
        "page": pagination.page,
        "pages": pagination.pages,
        "total": pagination.total,
        "per_page": per_page,
        "unread_count": unread_count,
        "active_high_count": high_count,
        "zones": zone_names,
    })


@alerts_bp.route("/api/alerts/<int:alert_id>/read", methods=["PUT"])
def mark_read(alert_id):
    alert = db.session.get(Alert, alert_id)
    if not alert:
        return jsonify({"error": "Alert not found."}), 404
    alert.is_read = True
    db.session.commit()
    return jsonify(alert.to_dict())


@alerts_bp.route("/api/alerts/<int:alert_id>/resolve", methods=["PUT"])
def resolve_alert(alert_id):
    alert = db.session.get(Alert, alert_id)
    if not alert:
        return jsonify({"error": "Alert not found."}), 404
    alert.is_resolved = True
    alert.is_read = True
    db.session.commit()
    return jsonify(alert.to_dict())


@alerts_bp.route("/api/alerts/mark-all-read", methods=["PUT"])
def mark_all_read():
    Alert.query.filter_by(is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"updated": True})


@alerts_bp.route("/api/alerts/clear-resolved", methods=["DELETE"])
def clear_resolved():
    deleted = Alert.query.filter_by(is_resolved=True).delete()
    db.session.commit()
    return jsonify({"deleted": deleted})


@alerts_bp.route("/api/alerts/evaluate", methods=["POST"])
def evaluate_alerts():
    created = AlertEngine.evaluate_all()
    return jsonify({"new_alerts": len(created)})
