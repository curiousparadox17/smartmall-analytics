import math
import random
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash

from database.db import db
from database.models import (
    User,
    MallZone,
    CrowdRecord,
    EntryExitRecord,
    CameraInfo,
    QueueRecord,
    StaffMember,
    HardwareDevice,
    Alert,
    SystemSetting,
)


def get_setting(key, default=None):
    setting = SystemSetting.query.filter_by(key=key).first()
    return setting.value if setting else default


def get_setting_int(key, default=0):
    try:
        return int(float(get_setting(key, default)))
    except (TypeError, ValueError):
        return default


def get_setting_float(key, default=0.0):
    try:
        return float(get_setting(key, default))
    except (TypeError, ValueError):
        return default


def get_thresholds():
    return {
        "moderate": get_setting_int("moderate_threshold", 50),
        "high": get_setting_int("high_threshold", 70),
        "critical": get_setting_int("critical_threshold", 90),
        "queue_wait": get_setting_float("queue_wait_threshold", 10.0),
        "staff_ratio": max(5, get_setting_int("staff_ratio", 25)),
    }


def _diurnal_factor(hour, weekday, category):
    """Realistic mall footfall multiplier between 0.08 and 1.0 by hour, weekday, and zone type."""
    # Mall hours peak afternoon (13:00) and evening (18:00-20:00)
    if hour < 9 or hour > 22:
        base = 0.08
    else:
        afternoon = math.exp(-((hour - 13.5) ** 2) / 10.0) * 0.55
        evening = math.exp(-((hour - 18.5) ** 2) / 9.0) * 0.78
        base = 0.18 + afternoon + evening

    weekend_boost = 1.24 if weekday >= 4 else 1.0  # Fri/Sat/Sun higher

    if category == "Dining":
        # Lunch & dinner spikes
        lunch = math.exp(-((hour - 13.0) ** 2) / 3.0) * 0.32
        dinner = math.exp(-((hour - 19.5) ** 2) / 3.5) * 0.35
        base = min(1.0, base * 0.8 + lunch + dinner)
    elif category == "Entertainment":
        # Cinema & gaming heavier after 15:00
        if hour >= 15:
            base *= 1.18
        else:
            base *= 0.65
    elif category == "Parking":
        base *= 0.85

    return max(0.06, min(0.98, base * weekend_boost))


def seed_initial_data():
    """Populate database once if empty; safe to call on every server startup."""
    rng = random.Random(42)
    now = datetime.now().replace(minute=0, second=0, microsecond=0)

    # 1. System Settings
    default_settings = [
        ("mall_name", "SmartMall Analytics", "Displayed Mall Name in header and reports"),
        ("operation_mode", "DEMO", "DEMO or LIVE_CAMERA"),
        ("moderate_threshold", "50", "Occupancy % threshold for Moderate crowd status"),
        ("high_threshold", "70", "Occupancy % threshold for High crowd status"),
        ("critical_threshold", "90", "Occupancy % threshold for Critical crowd alert"),
        ("queue_wait_threshold", "10.0", "Maximum queue waiting time in minutes before warning"),
        ("staff_ratio", "25", "Customers per staff member target ratio"),
        ("camera_default_source", "sample", "Default camera source: sample, webcam, or uploaded path"),
        ("demo_auto_simulate", "true", "Enable periodic demo simulation updates"),
        ("hardware_simulation_mode", "true", "Simulate ESP32 ultrasonic readings when physical hardware is offline"),
        ("hardware_occupancy_threshold", "10", "Entrance occupancy threshold before triggering Red LED"),
        ("hardware_detection_range_cm", "80", "HC-SR04 presence detection threshold distance in cm"),
        ("hardware_debounce_seconds", "3", "Cooldown seconds between consecutive entrance detections"),
        ("hardware_offline_timeout_seconds", "20", "Seconds before an inactive ESP32 is marked Offline"),
    ]
    for key, val, desc in default_settings:
        if not SystemSetting.query.filter_by(key=key).first():
            db.session.add(SystemSetting(key=key, value=val, description=desc))

    # 2. Admin User
    if User.query.count() == 0:
        db.session.add(
            User(
                username="admin",
                full_name="Admin",
                email="admin@smartmall.ai",
                role="Mall Operations Lead",
                password_hash=generate_password_hash("admin123"),
            )
        )
    else:
        existing_admin = User.query.filter_by(username="admin").first()
        if existing_admin and existing_admin.full_name != "Admin":
            existing_admin.full_name = "Admin"

    # 3. Mall Zones
    if MallZone.query.count() == 0:
        zones_data = [
            ("ZN-101", "Main Entrance", 0, 220, 168, 4, 3, "Entry", 0, 0),
            ("ZN-102", "Food Court", 1, 260, 238, 4, 3, "Dining", 1, 0),
            ("ZN-103", "Shopping Area", 0, 350, 248, 6, 4, "Retail", 2, 0),
            ("ZN-104", "Cinema", 2, 200, 146, 3, 2, "Entertainment", 0, 1),
            ("ZN-105", "Gaming Zone", 2, 140, 82, 2, 2, "Entertainment", 1, 1),
            ("ZN-106", "Parking Area", -1, 300, 118, 2, 2, "Parking", 2, 1),
            ("ZN-107", "Ground Floor Atrium", 0, 240, 128, 3, 2, "Retail", 0, 2),
            ("ZN-108", "First Floor Luxury Wing", 1, 180, 74, 2, 2, "Retail", 1, 2),
        ]
        for code, name, floor, cap, occ, staff, min_s, cat, fx, fy in zones_data:
            db.session.add(
                MallZone(
                    zone_code=code,
                    name=name,
                    floor=floor,
                    max_capacity=cap,
                    current_occupancy=occ,
                    assigned_staff=staff,
                    min_staff=min_s,
                    category=cat,
                    floor_x=fx,
                    floor_y=fy,
                )
            )
        db.session.flush()

    zones = MallZone.query.order_by(MallZone.id).all()
    zone_map = {z.name: z for z in zones}

    # 4. Cameras
    if CameraInfo.query.count() == 0:
        cameras = [
            ("CAM-01", "Main Entrance Gate A", zone_map["Main Entrance"].id, "sample", "Active", "Auto"),
            ("CAM-02", "Food Court Central", zone_map["Food Court"].id, "sample", "Standby", "Auto"),
            ("CAM-03", "Shopping Concourse", zone_map["Shopping Area"].id, "sample", "Standby", "Auto"),
            ("CAM-04", "Cinema Lobby Cam", zone_map["Cinema"].id, "0", "Offline", "Auto"),
        ]
        for code, name, zid, src, status, eng in cameras:
            db.session.add(
                CameraInfo(
                    camera_code=code,
                    name=name,
                    zone_id=zid,
                    stream_source=src,
                    status=status,
                    detector_engine=eng,
                    privacy_anonymized=True,
                )
            )

    # 5. Queues
    if QueueRecord.query.count() == 0:
        queues = [
            ("Food Court Express Lane", zone_map["Food Court"].id, 24, 3, 1.8, 18),
            ("Ticket Counters", zone_map["Cinema"].id, 14, 2, 2.0, 15),
            ("Shopping Billing Counters", zone_map["Shopping Area"].id, 16, 4, 2.2, 20),
            ("Cinema Booking Kiosk", zone_map["Cinema"].id, 9, 2, 1.5, 12),
            ("Main Entrance Security Check", zone_map["Main Entrance"].id, 12, 3, 0.9, 16),
        ]
        for qname, zid, ppl, cnt, stime, msize in queues:
            wait = round((ppl / max(1, cnt)) * stime, 1)
            db.session.add(
                QueueRecord(
                    queue_name=qname,
                    zone_id=zid,
                    people_in_queue=ppl,
                    active_counters=cnt,
                    avg_service_time_min=stime,
                    max_recommended_size=msize,
                    estimated_wait_min=wait,
                    data_source="simulated",
                )
            )

    # 6. Staff Members (32 total: 26 deployed across zones + 6 on standby reserve)
    if StaffMember.query.count() == 0:
        roles = ["Crowd Marshal", "Security Officer", "Customer Concierge", "Floor Supervisor"]
        idx = 1
        for z in zones:
            for _ in range(z.assigned_staff):
                db.session.add(
                    StaffMember(
                        staff_code=f"STF-{idx:03d}",
                        name=f"Staff Member {idx:02d}",
                        role=roles[idx % len(roles)],
                        shift="Day Shift" if idx % 2 == 0 else "Evening Shift",
                        assigned_zone_id=z.id,
                        status="On Duty",
                    )
                )
                idx += 1
        for _ in range(6):
            db.session.add(
                StaffMember(
                    staff_code=f"STF-{idx:03d}",
                    name=f"Reserve Staff {idx:02d}",
                    role="Rapid Response Marshal",
                    shift="Flexible Shift",
                    assigned_zone_id=None,
                    status="Standby",
                )
            )
            idx += 1

    # 7. Historical Crowd & Entry/Exit Records (last 30 days hourly, plus last 60 mins every 10 mins)
    if CrowdRecord.query.count() == 0:
        # 30 days hourly = 720 hours per zone -> ~5,760 records (fast to query and great for ML)
        records_to_add = []
        ee_to_add = []
        start_time = now - timedelta(days=30)

        for day_offset in range(30):
            day_dt = start_time + timedelta(days=day_offset)
            for hr in range(9, 23):  # Mall operating hours 09:00 - 22:00
                ts = day_dt.replace(hour=hr, minute=0, second=0, microsecond=0)
                if ts >= now:
                    continue
                for z in zones:
                    factor = _diurnal_factor(hr, ts.weekday(), z.category)
                    noise = rng.uniform(0.88, 1.12)
                    occ = int(max(4, min(z.max_capacity, z.max_capacity * factor * noise)))
                    pct = round((occ / z.max_capacity) * 100, 1)
                    records_to_add.append(
                        CrowdRecord(
                            zone_id=z.id,
                            occupancy_count=occ,
                            occupancy_pct=pct,
                            source="demo_simulation",
                            recorded_at=ts,
                        )
                    )
                    # Realistic entry/exit flow proportional to zone
                    entries = int(max(2, occ * rng.uniform(0.28, 0.45)))
                    exits = int(max(1, entries * rng.uniform(0.82, 1.12)))
                    ee_to_add.append(
                        EntryExitRecord(
                            zone_id=z.id,
                            entries=entries,
                            exits=exits,
                            source="demo_simulation",
                            recorded_at=ts,
                        )
                    )

        # Also add recent 1-hour fine-grained records (every 10 mins) up to current moment
        current_time = datetime.now().replace(second=0, microsecond=0)
        for step in range(6, 0, -1):
            ts = current_time - timedelta(minutes=step * 10)
            for z in zones:
                jitter = rng.randint(-8, 8)
                occ = max(4, min(z.max_capacity, z.current_occupancy + jitter))
                pct = round((occ / z.max_capacity) * 100, 1)
                records_to_add.append(
                    CrowdRecord(
                        zone_id=z.id,
                        occupancy_count=occ,
                        occupancy_pct=pct,
                        source="demo_simulation",
                        recorded_at=ts,
                    )
                )
                ee_to_add.append(
                    EntryExitRecord(
                        zone_id=z.id,
                        entries=rng.randint(8, 28),
                        exits=rng.randint(6, 25),
                        source="demo_simulation",
                        recorded_at=ts,
                    )
                )

        db.session.bulk_save_objects(records_to_add)
        db.session.bulk_save_objects(ee_to_add)

    # 8. Initial Alerts
    if Alert.query.count() == 0:
        now_dt = datetime.now()
        initial_alerts = [
            Alert(
                title="Critical Crowd Density Detected",
                description="Food Court occupancy reached 91.5% (238/260). Immediate crowd control and additional staff recommended.",
                zone_name="Food Court",
                priority="HIGH",
                category="Crowd",
                is_read=False,
                created_at=now_dt - timedelta(minutes=6),
            ),
            Alert(
                title="Queue Waiting Time Exceeded",
                description="Food Court Express Lane estimated wait is 14.4 min (threshold: 10.0 min).",
                zone_name="Food Court",
                priority="HIGH",
                category="Queue",
                is_read=False,
                created_at=now_dt - timedelta(minutes=11),
            ),
            Alert(
                title="High Zone Occupancy Warning",
                description="Main Entrance is at 76.4% capacity (168/220). Monitor inbound flow.",
                zone_name="Main Entrance",
                priority="MEDIUM",
                category="Crowd",
                is_read=False,
                created_at=now_dt - timedelta(minutes=18),
            ),
            Alert(
                title="Staff Shortage Detected",
                description="Food Court & Shopping Area require additional marshals based on current demand.",
                zone_name="Food Court",
                priority="MEDIUM",
                category="Staff",
                is_read=False,
                created_at=now_dt - timedelta(minutes=24),
            ),
            Alert(
                title="Demo Monitoring Active",
                description="System initialized in DEMO MODE with simulated telemetry and historical analytics dataset.",
                zone_name="Mall Wide",
                priority="LOW",
                category="System",
                is_read=True,
                created_at=now_dt - timedelta(minutes=40),
            ),
        ]
        db.session.add_all(initial_alerts)

    # 9. Default IoT Hardware Device (ESP32 + HC-SR04)
    if HardwareDevice.query.count() == 0 and "Main Entrance" in zone_map:
        db.session.add(
            HardwareDevice(
                device_id="ESP32-GATE-01",
                name="Main Entrance HC-SR04 Gate Sensor",
                zone_id=zone_map["Main Entrance"].id,
                last_distance_cm=None,
                presence_detected=False,
                device_status="Offline",
                source_mode="SIMULATED",
                occupancy_threshold=10,
                entrance_events_count=0,
                led_state="GREEN",
            )
        )

    db.session.commit()
