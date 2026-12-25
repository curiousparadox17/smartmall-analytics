from flask import Blueprint, jsonify, request
from database.db import db
from database.models import QueueRecord, MallZone
from ai.queue_estimator import QueueEstimator
from services.alert_engine import AlertEngine

queues_bp = Blueprint("queues", __name__)


@queues_bp.route("/api/queues", methods=["GET"])
def list_queues():
    data = QueueEstimator.get_all_queues()
    data["zones"] = [{"id": z.id, "name": z.name} for z in MallZone.query.order_by(MallZone.id).all()]
    return jsonify(data)


@queues_bp.route("/api/queues", methods=["POST"])
def create_or_update_queue():
    data = request.get_json(silent=True) or {}

    if data.get("id"):
        return update_queue(int(data["id"]))

    queue_name = (data.get("queue_name") or "").strip()
    if not queue_name:
        return jsonify({"error": "Queue name is required."}), 400

    try:
        zone_id = int(data.get("zone_id"))
        people = max(0, int(data.get("people_in_queue", 0)))
        counters = max(1, int(data.get("active_counters", 1)))
        service_time = max(0.2, float(data.get("avg_service_time_min", 2.0)))
        max_size = max(1, int(data.get("max_recommended_size", 15)))
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid numeric queue parameters."}), 400

    if not db.session.get(MallZone, zone_id):
        return jsonify({"error": "Selected zone does not exist."}), 404

    existing = QueueRecord.query.filter(QueueRecord.queue_name.ilike(queue_name)).first()
    if existing:
        updated = QueueEstimator.update_queue(
            existing.id, people, counters, service_time, max_size, data_source="manual"
        )
        AlertEngine.evaluate_all()
        return jsonify(updated)

    wait = QueueEstimator.calculate_wait_time(people, counters, service_time)
    q = QueueRecord(
        queue_name=queue_name,
        zone_id=zone_id,
        people_in_queue=people,
        active_counters=counters,
        avg_service_time_min=service_time,
        max_recommended_size=max_size,
        estimated_wait_min=wait,
        data_source="manual",
    )
    db.session.add(q)
    db.session.commit()
    AlertEngine.evaluate_all()
    return jsonify(q.to_dict()), 201


@queues_bp.route("/api/queues/<int:queue_id>", methods=["PUT"])
def update_queue(queue_id):
    data = request.get_json(silent=True) or {}
    try:
        updated = QueueEstimator.update_queue(
            queue_id=queue_id,
            people_in_queue=data.get("people_in_queue"),
            active_counters=data.get("active_counters"),
            avg_service_time_min=data.get("avg_service_time_min"),
            max_recommended_size=data.get("max_recommended_size"),
            data_source=data.get("data_source", "manual"),
        )
    except (TypeError, ValueError):
        return jsonify({"error": "Invalid numeric queue values."}), 400

    if not updated:
        return jsonify({"error": "Queue not found."}), 404

    AlertEngine.evaluate_all()
    return jsonify(updated)
