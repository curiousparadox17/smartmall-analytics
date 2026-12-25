from database.db import db
from database.models import QueueRecord
from database.seed import get_thresholds


class QueueEstimator:
    """
    Queue Waiting-Time Estimation:
    Estimated Waiting Time = (People in Queue / Active Counters) * Avg Service Time
    """

    @staticmethod
    def calculate_wait_time(people_in_queue, active_counters, avg_service_time_min):
        counters = max(1, int(active_counters))
        people = max(0, int(people_in_queue))
        service_time = max(0.2, float(avg_service_time_min))
        return round((people / counters) * service_time, 1)

    @classmethod
    def get_all_queues(cls):
        thresholds = get_thresholds()
        wait_threshold = thresholds["queue_wait"]
        queues = QueueRecord.query.order_by(QueueRecord.id).all()
        items = [q.to_dict(wait_threshold=wait_threshold) for q in queues]
        warning_count = sum(1 for item in items if item["exceeds_threshold"] or item["status"] in ("Warning", "Critical"))
        avg_wait = round(
            sum(item["estimated_wait_min"] for item in items) / max(1, len(items)), 1
        )
        return {
            "queues": items,
            "wait_threshold_min": wait_threshold,
            "warning_count": warning_count,
            "avg_wait_min": avg_wait,
            "total_queued_people": sum(item["people_in_queue"] for item in items),
        }

    @classmethod
    def update_queue(cls, queue_id, people_in_queue=None, active_counters=None,
                     avg_service_time_min=None, max_recommended_size=None, data_source="manual"):
        q = db.session.get(QueueRecord, queue_id)
        if not q:
            return None

        if people_in_queue is not None:
            q.people_in_queue = max(0, int(people_in_queue))
        if active_counters is not None:
            q.active_counters = max(1, int(active_counters))
        if avg_service_time_min is not None:
            q.avg_service_time_min = max(0.2, float(avg_service_time_min))
        if max_recommended_size is not None:
            q.max_recommended_size = max(1, int(max_recommended_size))

        q.data_source = data_source
        q.estimated_wait_min = cls.calculate_wait_time(
            q.people_in_queue, q.active_counters, q.avg_service_time_min
        )
        db.session.commit()
        thresholds = get_thresholds()
        return q.to_dict(wait_threshold=thresholds["queue_wait"])
