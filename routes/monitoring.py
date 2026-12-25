import os
import time
from datetime import datetime, timedelta
from flask import Blueprint, Response, current_app, jsonify, request
from werkzeug.utils import secure_filename

from database.models import CameraInfo, CrowdRecord, EntryExitRecord
from services.alert_engine import AlertEngine

monitoring_bp = Blueprint("monitoring", __name__)


def _allowed_file(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in current_app.config["ALLOWED_VIDEO_EXTENSIONS"]


@monitoring_bp.route("/api/monitoring/status", methods=["GET"])
def monitoring_status():
    session = current_app.extensions["monitoring_session"]
    cameras = [c.to_dict() for c in CameraInfo.query.order_by(CameraInfo.id).all()]
    stats = session.get_stats()
    stats["cameras"] = cameras
    return jsonify(stats)


@monitoring_bp.route("/api/monitoring/start", methods=["POST"])
def start_monitoring():
    data = request.get_json(silent=True) or {}
    source_type = data.get("source_type", "sample")
    source_path = data.get("source_path")

    session = current_app.extensions["monitoring_session"]
    ok, msg = session.start(source_type=source_type, source_path=source_path)

    if ok:
        AlertEngine.create_alert(
            title="Live Monitoring Started",
            description=msg,
            zone_name="Main Entrance",
            priority="LOW",
            category="System",
            cooldown_minutes=1,
        )
        return jsonify({"started": True, "message": msg, "stats": session.get_stats()})

    return jsonify({"started": False, "error": msg, "stats": session.get_stats()}), 400


@monitoring_bp.route("/api/monitoring/stop", methods=["POST"])
def stop_monitoring():
    session = current_app.extensions["monitoring_session"]
    session.stop()
    return jsonify({"stopped": True, "stats": session.get_stats()})


@monitoring_bp.route("/api/monitoring/upload", methods=["POST"])
def upload_video():
    if "video" not in request.files:
        return jsonify({"error": "No video file provided in form field 'video'."}), 400

    file = request.files["video"]
    if not file or not file.filename:
        return jsonify({"error": "Empty filename."}), 400
    if not _allowed_file(file.filename):
        return jsonify({"error": "Unsupported video format. Use MP4, AVI, MOV, MKV, or WEBM."}), 400

    filename = secure_filename(file.filename)
    os.makedirs(current_app.config["UPLOAD_FOLDER"], exist_ok=True)
    save_path = os.path.join(current_app.config["UPLOAD_FOLDER"], filename)
    file.save(save_path)

    session = current_app.extensions["monitoring_session"]
    ok, msg = session.start(source_type="uploaded", source_path=save_path)
    if not ok:
        return jsonify({"error": msg, "stats": session.get_stats()}), 400

    AlertEngine.create_alert(
        title="CCTV Video Analysis Started",
        description=f"Processing uploaded video '{filename}' for anonymous person detection.",
        zone_name="Mall Wide",
        priority="LOW",
        category="System",
        cooldown_minutes=1,
    )
    return jsonify({"uploaded": True, "filename": filename, "message": msg, "stats": session.get_stats()})


@monitoring_bp.route("/api/monitoring/feed")
def video_feed():
    session = current_app.extensions["monitoring_session"]

    def generate():
        while True:
            frame_bytes = session.get_latest_jpeg()
            yield (
                b"--frame\r\n"
                b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n"
            )
            time.sleep(0.1)

    return Response(generate(), mimetype="multipart/x-mixed-replace; boundary=frame")


@monitoring_bp.route("/api/crowd/live", methods=["GET"])
def crowd_live():
    session = current_app.extensions["monitoring_session"]
    return jsonify(session.get_stats())


@monitoring_bp.route("/api/crowd/history", methods=["GET"])
def crowd_history():
    hours = int(request.args.get("hours", 24))
    zone_id = request.args.get("zone_id", type=int)
    cutoff = datetime.now() - timedelta(hours=hours)

    q = CrowdRecord.query.filter(CrowdRecord.recorded_at >= cutoff)
    if zone_id:
        q = q.filter(CrowdRecord.zone_id == zone_id)
    records = q.order_by(CrowdRecord.recorded_at.desc()).limit(200).all()

    ee_q = EntryExitRecord.query.filter(EntryExitRecord.recorded_at >= cutoff)
    if zone_id:
        ee_q = ee_q.filter(EntryExitRecord.zone_id == zone_id)
    ee_records = ee_q.order_by(EntryExitRecord.recorded_at.desc()).limit(200).all()

    return jsonify({
        "crowd_records": [r.to_dict() for r in records],
        "entry_exit_records": [r.to_dict() for r in ee_records],
    })
