from datetime import datetime, timedelta
from database.db import db
from database.models import Alert, MallZone, QueueRecord
from database.seed import get_thresholds
from ai.staff_optimizer import StaffOptimizer


class AlertEngine:
    """Automatic threshold-based alert generation with deduplication cooldown."""

    @staticmethod
    def _recent_alert_exists(title, zone_name, minutes=15):
        cutoff = datetime.now() - timedelta(minutes=minutes)
        return (
            Alert.query.filter(
                Alert.title == title,
                Alert.zone_name == zone_name,
                Alert.is_resolved.is_(False),
                Alert.created_at >= cutoff,
            ).first()
            is not None
        )

    @classmethod
    def create_alert(cls, title, description, zone_name="Mall Wide", priority="LOW", category="System", cooldown_minutes=10):
        if cooldown_minutes > 0 and cls._recent_alert_exists(title, zone_name, minutes=cooldown_minutes):
            return None
        alert = Alert(
            title=title,
            description=description,
            zone_name=zone_name,
            priority=priority,
            category=category,
        )
        db.session.add(alert)
        db.session.commit()
        return alert

    @classmethod
    def evaluate_all(cls):
        """Evaluate zones, queues, and staff coverage against system thresholds."""
        thresholds = get_thresholds()
        created = []

        # 1. Zone occupancy checks
        for z in MallZone.query.all():
            pct = z.occupancy_pct
            if pct >= thresholds["critical"]:
                a = cls.create_alert(
                    title="Critical Crowd Density Detected",
                    description=(
                        f"{z.name} reached {pct}% capacity ({z.current_occupancy}/{z.max_capacity}). "
                        "Immediate crowd diversion and additional marshals advised."
                    ),
                    zone_name=z.name,
                    priority="HIGH",
                    category="Crowd",
                    cooldown_minutes=15,
                )
                if a:
                    created.append(a)
            elif pct >= thresholds["high"]:
                a = cls.create_alert(
                    title="High Zone Occupancy Warning",
                    description=(
                        f"{z.name} is at {pct}% capacity ({z.current_occupancy}/{z.max_capacity}), "
                        f"exceeding the {thresholds['high']}% threshold."
                    ),
                    zone_name=z.name,
                    priority="MEDIUM",
                    category="Crowd",
                    cooldown_minutes=20,
                )
                if a:
                    created.append(a)

        # 2. Queue waiting time checks
        wait_limit = thresholds["queue_wait"]
        for q in QueueRecord.query.all():
            if q.estimated_wait_min > wait_limit:
                a = cls.create_alert(
                    title="Queue Waiting Time Exceeded",
                    description=(
                        f"{q.queue_name} wait time is {q.estimated_wait_min:.1f} min "
                        f"({q.people_in_queue} in queue across {q.active_counters} counters; threshold {wait_limit:.1f} min)."
                    ),
                    zone_name=q.zone.name if q.zone else "Mall Wide",
                    priority="HIGH",
                    category="Queue",
                    cooldown_minutes=15,
                )
                if a:
                    created.append(a)

        # 3. Staff shortage checks
        staff_plan = StaffOptimizer.compute_recommendations()
        for rec in staff_plan["recommendations"]:
            if rec["delta"] >= 2:
                a = cls.create_alert(
                    title="Staff Shortage Detected",
                    description=(
                        f"{rec['zone_name']} has {rec['current_staff']} staff assigned, "
                        f"but {rec['recommended_staff']} are recommended ({rec['occupancy_pct']}% occupancy)."
                    ),
                    zone_name=rec["zone_name"],
                    priority="MEDIUM",
                    category="Staff",
                    cooldown_minutes=20,
                )
                if a:
                    created.append(a)

        return created
