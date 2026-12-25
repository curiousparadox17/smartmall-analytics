import os
from flask import Flask, jsonify

from config import Config
from database.db import init_db
from routes import register_blueprints
from ai.crowd_counter import CrowdMonitoringSession, ensure_sample_video


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(os.path.dirname(app.config["DEFAULT_DB_PATH"]), exist_ok=True)

    # Initialize SQLite/MySQL database and idempotent sample seeding
    init_db(app)

    # Ensure sample CCTV demo video exists for instant demonstration
    ensure_sample_video(app.config["SAMPLE_VIDEO_PATH"])

    # Attach thread-safe Computer Vision monitoring session
    app.extensions["monitoring_session"] = CrowdMonitoringSession(
        weights_path=app.config["YOLO_WEIGHTS_PATH"],
        sample_video_path=app.config["SAMPLE_VIDEO_PATH"],
    )

    register_blueprints(app)

    @app.errorhandler(404)
    def not_found(err):
        return jsonify({"error": "Resource not found"}), 404

    @app.errorhandler(500)
    def server_error(err):
        return jsonify({"error": "Internal server error"}), 500

    return app


if __name__ == "__main__":
    app = create_app()
    host = os.environ.get("FLASK_HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", 5000))
    app.run(host=host, port=port, debug=False, threaded=True)
