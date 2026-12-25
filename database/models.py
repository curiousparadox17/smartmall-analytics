from datetime import datetime, timezone
from database.db import db


def utcnow():
    """Return naive UTC datetime compatible with both SQLite and MySQL."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    role = db.Column(db.String(40), default="Mall Administrator", nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    def to_dict(self):
        return {
            "id": self.id,
            "username": self.username,
            "full_name": self.full_name,
            "email": self.email,
            "role": self.role,
            "created_at": self.created_at.isoformat(),
        }


class MallZone(db.Model):
    __tablename__ = "mall_zones"

    id = db.Column(db.Integer, primary_key=True)
    zone_code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), unique=True, nullable=False)
    floor = db.Column(db.Integer, default=0, nullable=False)  # -1=Basement, 0=Ground, 1=First, 2=Second
    max_capacity = db.Column(db.Integer, nullable=False)
    current_occupancy = db.Column(db.Integer, default=0, nullable=False)
    assigned_staff = db.Column(db.Integer, default=2, nullable=False)
    min_staff = db.Column(db.Integer, default=2, nullable=False)
    category = db.Column(db.String(50), default="Retail", nullable=False)
    floor_x = db.Column(db.Integer, default=0, nullable=False)
    floor_y = db.Column(db.Integer, default=0, nullable=False)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    crowd_records = db.relationship("CrowdRecord", backref="zone", lazy=True, cascade="all, delete-orphan")
    entry_exits = db.relationship("EntryExitRecord", backref="zone", lazy=True, cascade="all, delete-orphan")
    queues = db.relationship("QueueRecord", backref="zone", lazy=True, cascade="all, delete-orphan")

    @property
    def occupancy_pct(self):
        if self.max_capacity <= 0:
            return 0.0
        return round((self.current_occupancy / self.max_capacity) * 100, 1)

    def get_status(self, moderate=50, high=70, critical=90):
        pct = self.occupancy_pct
        if pct >= critical:
            return "Critical"
        if pct >= high:
            return "High"
        if pct >= moderate:
            return "Moderate"
        return "Low"

    def to_dict(self, moderate=50, high=70, critical=90):
        return {
            "id": self.id,
            "zone_code": self.zone_code,
            "name": self.name,
            "floor": self.floor,
            "floor_label": (
                "Basement" if self.floor < 0
                else ("Ground Floor" if self.floor == 0 else f"Floor {self.floor}")
            ),
            "max_capacity": self.max_capacity,
            "current_occupancy": self.current_occupancy,
            "occupancy_pct": self.occupancy_pct,
            "status": self.get_status(moderate, high, critical),
            "assigned_staff": self.assigned_staff,
            "min_staff": self.min_staff,
            "category": self.category,
            "floor_x": self.floor_x,
            "floor_y": self.floor_y,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class CrowdRecord(db.Model):
    __tablename__ = "crowd_records"

    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=False, index=True)
    occupancy_count = db.Column(db.Integer, nullable=False)
    occupancy_pct = db.Column(db.Float, nullable=False)
    source = db.Column(db.String(30), default="demo_simulation", nullable=False)  # demo_simulation | camera_cv
    recorded_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else None,
            "occupancy_count": self.occupancy_count,
            "occupancy_pct": self.occupancy_pct,
            "source": self.source,
            "recorded_at": self.recorded_at.isoformat(),
        }


class EntryExitRecord(db.Model):
    __tablename__ = "entry_exit_records"

    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=False, index=True)
    entries = db.Column(db.Integer, default=0, nullable=False)
    exits = db.Column(db.Integer, default=0, nullable=False)
    source = db.Column(db.String(30), default="demo_simulation", nullable=False)
    recorded_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else None,
            "entries": self.entries,
            "exits": self.exits,
            "source": self.source,
            "recorded_at": self.recorded_at.isoformat(),
        }


class CameraInfo(db.Model):
    __tablename__ = "camera_info"

    id = db.Column(db.Integer, primary_key=True)
    camera_code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=True)
    stream_source = db.Column(db.String(255), default="0", nullable=False)  # 0 for webcam, file path, or RTSP
    status = db.Column(db.String(30), default="Standby", nullable=False)  # Active | Standby | Offline
    detector_engine = db.Column(db.String(50), default="Auto", nullable=False)
    privacy_anonymized = db.Column(db.Boolean, default=True, nullable=False)
    last_active_at = db.Column(db.DateTime, nullable=True)

    zone = db.relationship("MallZone", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "camera_code": self.camera_code,
            "name": self.name,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else "Mall Wide",
            "stream_source": self.stream_source,
            "status": self.status,
            "detector_engine": self.detector_engine,
            "privacy_anonymized": self.privacy_anonymized,
            "last_active_at": self.last_active_at.isoformat() if self.last_active_at else None,
        }


class QueueRecord(db.Model):
    __tablename__ = "queue_records"

    id = db.Column(db.Integer, primary_key=True)
    queue_name = db.Column(db.String(100), unique=True, nullable=False)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=False)
    people_in_queue = db.Column(db.Integer, default=0, nullable=False)
    active_counters = db.Column(db.Integer, default=2, nullable=False)
    avg_service_time_min = db.Column(db.Float, default=2.0, nullable=False)
    max_recommended_size = db.Column(db.Integer, default=15, nullable=False)
    estimated_wait_min = db.Column(db.Float, default=0.0, nullable=False)
    data_source = db.Column(db.String(30), default="simulated", nullable=False)  # simulated | manual | camera_cv
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self, wait_threshold=10.0):
        if self.estimated_wait_min >= wait_threshold or self.people_in_queue >= self.max_recommended_size:
            status = "Critical" if self.estimated_wait_min >= wait_threshold * 1.4 else "Warning"
        elif self.estimated_wait_min >= wait_threshold * 0.6 or self.people_in_queue >= self.max_recommended_size * 0.7:
            status = "Moderate"
        else:
            status = "Normal"

        return {
            "id": self.id,
            "queue_name": self.queue_name,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else None,
            "people_in_queue": self.people_in_queue,
            "active_counters": self.active_counters,
            "avg_service_time_min": round(self.avg_service_time_min, 2),
            "max_recommended_size": self.max_recommended_size,
            "estimated_wait_min": round(self.estimated_wait_min, 1),
            "status": status,
            "exceeds_threshold": self.estimated_wait_min > wait_threshold,
            "data_source": self.data_source,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class StaffMember(db.Model):
    __tablename__ = "staff_members"

    id = db.Column(db.Integer, primary_key=True)
    staff_code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    role = db.Column(db.String(60), nullable=False)  # Security, Crowd Marshal, Support, Concierge
    shift = db.Column(db.String(30), default="Day Shift", nullable=False)
    assigned_zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=True)
    status = db.Column(db.String(30), default="On Duty", nullable=False)  # On Duty | Standby | Off Duty

    assigned_zone = db.relationship("MallZone", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "staff_code": self.staff_code,
            "name": self.name,
            "role": self.role,
            "shift": self.shift,
            "assigned_zone_id": self.assigned_zone_id,
            "assigned_zone_name": self.assigned_zone.name if self.assigned_zone else "Unassigned Pool",
            "status": self.status,
        }


class StaffAllocation(db.Model):
    __tablename__ = "staff_allocations"

    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=False)
    previous_staff = db.Column(db.Integer, nullable=False)
    recommended_staff = db.Column(db.Integer, nullable=False)
    applied_staff = db.Column(db.Integer, nullable=False)
    action = db.Column(db.String(40), nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    applied = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    zone = db.relationship("MallZone", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else None,
            "previous_staff": self.previous_staff,
            "recommended_staff": self.recommended_staff,
            "applied_staff": self.applied_staff,
            "action": self.action,
            "reason": self.reason,
            "applied": self.applied,
            "created_at": self.created_at.isoformat(),
        }


class CrowdPrediction(db.Model):
    __tablename__ = "crowd_predictions"

    id = db.Column(db.Integer, primary_key=True)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=True)  # None = Mall-wide
    horizon_minutes = db.Column(db.Integer, nullable=False)  # 15, 30, 60
    predicted_count = db.Column(db.Integer, nullable=False)
    predicted_pct = db.Column(db.Float, nullable=False)
    risk_level = db.Column(db.String(30), nullable=False)
    model_used = db.Column(db.String(80), nullable=False)
    confidence_note = db.Column(db.String(255), nullable=True)
    target_time = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)

    zone = db.relationship("MallZone", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else "All Mall Zones",
            "horizon_minutes": self.horizon_minutes,
            "predicted_count": self.predicted_count,
            "predicted_pct": round(self.predicted_pct, 1),
            "risk_level": self.risk_level,
            "model_used": self.model_used,
            "confidence_note": self.confidence_note,
            "target_time": self.target_time.isoformat(),
            "created_at": self.created_at.isoformat(),
        }


class Alert(db.Model):
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    zone_name = db.Column(db.String(100), default="Mall Wide", nullable=False)
    priority = db.Column(db.String(20), default="MEDIUM", nullable=False, index=True)  # HIGH | MEDIUM | LOW
    category = db.Column(db.String(40), default="Crowd", nullable=False)
    is_read = db.Column(db.Boolean, default=False, nullable=False)
    is_resolved = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "zone_name": self.zone_name,
            "priority": self.priority,
            "category": self.category,
            "is_read": self.is_read,
            "is_resolved": self.is_resolved,
            "created_at": self.created_at.isoformat(),
        }


class SystemSetting(db.Model):
    __tablename__ = "system_settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    def to_dict(self):
        return {
            "key": self.key,
            "value": self.value,
            "description": self.description,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class HardwareDevice(db.Model):
    __tablename__ = "hardware_devices"

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.String(60), unique=True, nullable=False, index=True)
    name = db.Column(db.String(100), default="Entrance Ultrasonic Counter", nullable=False)
    zone_id = db.Column(db.Integer, db.ForeignKey("mall_zones.id"), nullable=True)
    last_distance_cm = db.Column(db.Float, nullable=True)
    presence_detected = db.Column(db.Boolean, default=False, nullable=False)
    device_status = db.Column(db.String(30), default="Offline", nullable=False)  # Online | Offline | Simulated
    source_mode = db.Column(db.String(20), default="SIMULATED", nullable=False)  # HARDWARE | SIMULATED
    occupancy_threshold = db.Column(db.Integer, default=10, nullable=False)
    entrance_events_count = db.Column(db.Integer, default=0, nullable=False)
    led_state = db.Column(db.String(20), default="GREEN", nullable=False)  # GREEN | RED
    last_event_at = db.Column(db.DateTime, nullable=True)
    last_seen_at = db.Column(db.DateTime, nullable=True)
    updated_at = db.Column(db.DateTime, default=utcnow, onupdate=utcnow, nullable=False)

    zone = db.relationship("MallZone", lazy=True)

    def to_dict(self):
        return {
            "id": self.id,
            "device_id": self.device_id,
            "name": self.name,
            "zone_id": self.zone_id,
            "zone_name": self.zone.name if self.zone else "Main Entrance",
            "last_distance_cm": round(self.last_distance_cm, 1) if self.last_distance_cm is not None else None,
            "presence_detected": self.presence_detected,
            "device_status": self.device_status,
            "source_mode": self.source_mode,
            "occupancy_threshold": self.occupancy_threshold,
            "entrance_events_count": self.entrance_events_count,
            "led_state": self.led_state,
            "last_event_at": self.last_event_at.isoformat() if self.last_event_at else None,
            "last_seen_at": self.last_seen_at.isoformat() if self.last_seen_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class HardwareSensorReading(db.Model):
    __tablename__ = "hardware_sensor_readings"

    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.String(60), nullable=False, index=True)
    distance_cm = db.Column(db.Float, nullable=False)
    presence_detected = db.Column(db.Boolean, default=False, nullable=False)
    counted_event = db.Column(db.Boolean, default=False, nullable=False)
    led_state = db.Column(db.String(20), default="GREEN", nullable=False)
    source_mode = db.Column(db.String(20), default="SIMULATED", nullable=False)  # HARDWARE | SIMULATED
    device_status = db.Column(db.String(30), default="Online", nullable=False)
    device_timestamp = db.Column(db.String(80), nullable=True)
    recorded_at = db.Column(db.DateTime, default=utcnow, nullable=False, index=True)

    def to_dict(self):
        return {
            "id": self.id,
            "device_id": self.device_id,
            "distance_cm": round(self.distance_cm, 1),
            "presence_detected": self.presence_detected,
            "counted_event": self.counted_event,
            "led_state": self.led_state,
            "source_mode": self.source_mode,
            "device_status": self.device_status,
            "device_timestamp": self.device_timestamp,
            "recorded_at": self.recorded_at.isoformat(),
        }
