import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    """Application configuration compatible with SQLite (default) and MySQL."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "smartmall-analytics-dev-secret-2026")

    # Supports MySQL via DATABASE_URL e.g. mysql+pymysql://user:pass@localhost/smartmall
    DEFAULT_DB_PATH = BASE_DIR / "database" / "smart_mall.db"
    _raw_db_url = os.environ.get("DATABASE_URL", "")
    if _raw_db_url.startswith("postgres://"):
        _raw_db_url = _raw_db_url.replace("postgres://", "postgresql://", 1)
    SQLALCHEMY_DATABASE_URI = _raw_db_url or f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = (
        {"pool_pre_ping": True, "pool_recycle": 280}
        if not SQLALCHEMY_DATABASE_URI.startswith("sqlite")
        else {}
    )

    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    ALLOWED_VIDEO_EXTENSIONS = {"mp4", "avi", "mov", "mkv", "webm"}
    MAX_CONTENT_LENGTH = 200 * 1024 * 1024  # 200 MB max upload

    # AI / Computer Vision paths
    YOLO_WEIGHTS_PATH = os.environ.get(
        "YOLO_WEIGHTS_PATH", str(BASE_DIR / "ai" / "weights" / "yolov8n.pt")
    )
    SAMPLE_VIDEO_PATH = str(BASE_DIR / "uploads" / "sample_mall_cctv.mp4")

    # Default operational thresholds
    DEFAULT_MALL_NAME = "SmartMall Analytics"
    DEFAULT_MODERATE_THRESHOLD = 50
    DEFAULT_HIGH_THRESHOLD = 70
    DEFAULT_CRITICAL_THRESHOLD = 90
    DEFAULT_QUEUE_WAIT_THRESHOLD = 10.0  # minutes
    DEFAULT_STAFF_RATIO = 25  # 1 staff per 25 customers
