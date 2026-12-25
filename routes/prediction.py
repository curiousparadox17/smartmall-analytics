from flask import Blueprint, jsonify, request
from ai.crowd_prediction import CrowdPredictor

prediction_bp = Blueprint("prediction", __name__)
_predictor = CrowdPredictor()


@prediction_bp.route("/api/predictions", methods=["GET"])
def get_predictions():
    zone_id = request.args.get("zone_id", type=int)
    result = _predictor.generate_predictions(persist=False, zone_id=zone_id)
    return jsonify(result)


@prediction_bp.route("/api/predictions/generate", methods=["POST"])
def generate_predictions():
    data = request.get_json(silent=True) or {}
    zone_id = data.get("zone_id")
    if zone_id == "all" or zone_id == "":
        zone_id = None
    elif zone_id is not None:
        try:
            zone_id = int(zone_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid zone_id"}), 400

    result = _predictor.generate_predictions(persist=True, zone_id=zone_id, force_retrain=True)
    return jsonify(result)
