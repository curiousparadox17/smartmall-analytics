import random
from datetime import datetime
from database.db import db
from database.models import MallZone, CrowdRecord, EntryExitRecord, QueueRecord
from database.seed import get_setting
from ai.queue_estimator import QueueEstimator
from services.alert_engine import AlertEngine


class DemoSimulator:
    """
    Controlled Demo Mode simulator.
    Generates realistic entry/exit events, zone occupancy variations, and queue fluctuations
    while clearly tagging all generated records with source='demo_simulation'.
    """

    @staticmethod
    def is_demo_mode():
        return get_setting("operation_mode", "DEMO") == "DEMO"

    @classmethod
    def step(cls, force=False):
        if not force and not cls.is_demo_mode():
            return {"skipped": True, "reason": "System is in LIVE_CAMERA mode"}

        now = datetime.now()
        zones = MallZone.query.all()
        total_entries = 0
        total_exits = 0

        for z in zones:
            # Realistic bounded random walk biased toward zone capacity patterns
            swing = max(3, int(z.max_capacity * 0.045))
            entries = random.randint(2, swing + 4)
            exits = random.randint(2, swing + 3)

            # Mean reversion so zones don't stay permanently pinned at 0% or 100%
            pct = z.occupancy_pct
            if pct > 88:
                exits += random.randint(3, 7)
            elif pct < 25:
                entries += random.randint(3, 7)

            new_occ = max(4, min(z.max_capacity, z.current_occupancy + (entries - exits)))
            z.current_occupancy = new_occ
            z.updated_at = now

            db.session.add(
                CrowdRecord(
                    zone_id=z.id,
                    occupancy_count=new_occ,
                    occupancy_pct=round((new_occ / max(1, z.max_capacity)) * 100, 1),
                    source="demo_simulation",
                    recorded_at=now,
                )
            )
            db.session.add(
                EntryExitRecord(
                    zone_id=z.id,
                    entries=entries,
                    exits=exits,
                    source="demo_simulation",
                    recorded_at=now,
                )
            )
            total_entries += entries
            total_exits += exits

        # Update queues proportionally
        for q in QueueRecord.query.all():
            if q.data_source == "manual":
                continue
            delta = random.randint(-3, 4)
            q.people_in_queue = max(1, min(q.max_recommended_size + 10, q.people_in_queue + delta))
            q.estimated_wait_min = QueueEstimator.calculate_wait_time(
                q.people_in_queue, q.active_counters, q.avg_service_time_min
            )
            q.data_source = "simulated"
            q.updated_at = now

        db.session.commit()
        new_alerts = AlertEngine.evaluate_all()

        return {
            "skipped": False,
            "timestamp": now.isoformat(),
            "entries_added": total_entries,
            "exits_added": total_exits,
            "alerts_generated": len(new_alerts),
            "mode": get_setting("operation_mode", "DEMO"),
        }
