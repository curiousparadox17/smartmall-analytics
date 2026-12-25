import os
import tempfile
import pytest

from app import create_app
from config import Config
from database.db import db
from database.seed import seed_initial_data
from ai.queue_estimator import QueueEstimator
from ai.crowd_counter import CentroidTracker


class TestConfig(Config):
    TESTING = True
    _tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    _tmp.close()
    SQLALCHEMY_DATABASE_URI = f"sqlite:///{_tmp.name}"


@pytest.fixture(scope="module")
def client():
    app = create_app(TestConfig)
    with app.test_client() as client:
        yield client
    session = app.extensions.get("monitoring_session")
    if session:
        session.stop()


def test_all_pages_render(client):
    pages = [
        "/",
        "/dashboard",
        "/monitoring",
        "/zones",
        "/analytics",
        "/predictions",
        "/queues",
        "/staff",
        "/alerts",
        "/reports",
        "/settings",
    ]
    for path in pages:
        resp = client.get(path)
        assert resp.status_code == 200, f"Page {path} failed"
        assert b"SmartMall" in resp.data


def test_idempotent_seed(client):
    with client.application.app_context():
        from database.models import MallZone
        initial_count = MallZone.query.count()
        seed_initial_data()
        assert MallZone.query.count() == initial_count


def test_dashboard_ranges(client):
    for rng in ("1h", "today", "7d", "30d"):
        resp = client.get(f"/api/dashboard?range={rng}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert "kpis" in data
        assert "footfall_chart" in data
        assert len(data["zones"]) >= 8


def test_zones_crud_and_filters(client):
    # Create
    resp = client.post(
        "/api/zones",
        json={
            "name": "Test Rooftop Lounge",
            "floor": 2,
            "max_capacity": 120,
            "current_occupancy": 60,
            "assigned_staff": 3,
        },
    )
    assert resp.status_code == 201
    created = resp.get_json()
    zid = created["id"]
    assert created["occupancy_pct"] == 50.0

    # Filter
    f_resp = client.get("/api/zones?floor=2&search=Rooftop")
    assert f_resp.status_code == 200
    assert len(f_resp.get_json()["zones"]) == 1

    # Details
    d_resp = client.get(f"/api/zones/{zid}/details")
    assert d_resp.status_code == 200

    # Update
    u_resp = client.put(f"/api/zones/{zid}", json={"current_occupancy": 96})
    assert u_resp.status_code == 200
    assert u_resp.get_json()["occupancy_pct"] == 80.0

    # Delete
    del_resp = client.delete(f"/api/zones/{zid}")
    assert del_resp.status_code == 200


def test_queue_formula_and_api(client):
    wait = QueueEstimator.calculate_wait_time(people_in_queue=18, active_counters=3, avg_service_time_min=2.0)
    assert wait == 12.0

    resp = client.get("/api/queues")
    assert resp.status_code == 200
    queues = resp.get_json()["queues"]
    assert len(queues) >= 5

    qid = queues[0]["id"]
    upd = client.put(f"/api/queues/{qid}", json={"people_in_queue": 15, "active_counters": 3, "avg_service_time_min": 2.0})
    assert upd.status_code == 200
    assert upd.get_json()["estimated_wait_min"] == 10.0


def test_analytics_and_predictions(client):
    an = client.get("/api/analytics")
    assert an.status_code == 200
    an_data = an.get_json()
    assert len(an_data["charts"]) == 7

    pred = client.post("/api/predictions/generate", json={})
    assert pred.status_code == 200
    p_data = pred.get_json()
    assert p_data["is_trained_ml"] is True
    assert len(p_data["horizon_cards"]) == 3


def test_staff_optimizer_and_apply(client):
    rec = client.get("/api/staff/recommendations")
    assert rec.status_code == 200
    assert len(rec.get_json()["recommendations"]) >= 8

    apply_resp = client.post("/api/staff/apply-recommendations")
    assert apply_resp.status_code == 200
    assert apply_resp.get_json()["status"] == "applied"


def test_alerts_and_reports_and_settings(client):
    al = client.get("/api/alerts")
    assert al.status_code == 200
    alerts = al.get_json()["alerts"]
    assert len(alerts) > 0

    aid = alerts[0]["id"]
    assert client.put(f"/api/alerts/{aid}/read").status_code == 200
    assert client.put(f"/api/alerts/{aid}/resolve").status_code == 200

    # Reports
    rep = client.get("/api/reports?type=daily_footfall")
    assert rep.status_code == 200
    csv_resp = client.get("/api/reports/export/csv?type=zone_distribution")
    assert csv_resp.status_code == 200
    assert b"Zone Code" in csv_resp.data
    pdf_resp = client.get("/api/reports/export/pdf?type=staff_allocation")
    assert pdf_resp.status_code == 200
    assert pdf_resp.data[:4] == b"%PDF"

    # Settings validation & save
    bad = client.put("/api/settings", json={"settings": {"moderate_threshold": 80, "high_threshold": 60, "critical_threshold": 90}})
    assert bad.status_code == 400
    ok = client.put("/api/settings", json={"settings": {"mall_name": "SmartMall Analytics", "moderate_threshold": 50, "high_threshold": 70, "critical_threshold": 90, "queue_wait_threshold": 10, "staff_ratio": 25}})
    assert ok.status_code == 200


def test_demo_tick_and_cv_monitoring(client):
    tick = client.post("/api/demo/tick", json={"force": True})
    assert tick.status_code == 200
    assert tick.get_json()["skipped"] is False

    # CentroidTracker unit check
    tracker = CentroidTracker()
    t1 = tracker.update([(100, 100), (250, 200)])
    assert len(t1) == 2
    t2 = tracker.update([(105, 104), (255, 205)])
    assert list(t2.keys()) == list(t1.keys())

    # Start & stop sample CV monitoring
    start = client.post("/api/monitoring/start", json={"source_type": "sample"})
    assert start.status_code == 200
    status = client.get("/api/monitoring/status")
    assert status.status_code == 200
    assert status.get_json()["running"] is True
    stop = client.post("/api/monitoring/stop")
    assert stop.status_code == 200


def test_iot_hardware_integration(client):
    from datetime import datetime, timedelta
    from database.models import HardwareDevice

    # 1. Initial hardware status (simulation mode enabled by default)
    st = client.get("/api/hardware/status")
    assert st.status_code == 200
    st_data = st.get_json()
    assert st_data["simulation_mode"] is True
    assert st_data["is_simulated"] is True
    assert st_data["device"]["led_state"] == "GREEN"

    # 2. Simulated reading works when hardware is offline and tags SIMULATED
    sim = client.post("/api/hardware/simulate-tick")
    assert sim.status_code == 201
    sim_data = sim.get_json()
    assert sim_data["source_mode"] == "SIMULATED"
    assert sim_data["reading"]["source_mode"] == "SIMULATED"

    # Reset counter before testing real ESP32 flow
    assert client.post("/api/hardware/reset-counter").status_code == 200

    # 3. Validation errors on POST /api/hardware/sensor-data
    assert client.post("/api/hardware/sensor-data", json={}).status_code == 400
    assert client.post("/api/hardware/sensor-data", json={"device_id": "ESP32-GATE-01", "distance_cm": -5}).status_code == 400

    # 4. Real ESP32 sensor POST switches automatically to HARDWARE mode & counts first presence
    r1 = client.post(
        "/api/hardware/sensor-data",
        json={
            "device_id": "ESP32-GATE-01",
            "distance_cm": 42.0,
            "presence_detected": True,
            "timestamp": "1000",
            "device_status": "Online",
        },
    )
    assert r1.status_code == 201
    d1 = r1.get_json()
    assert d1["source_mode"] == "HARDWARE"
    assert d1["counted_event"] is True
    assert d1["entrance_events_count"] == 1
    assert d1["led_state"] == "GREEN"

    # 5. Immediate repeat POST within debounce window must NOT double-count
    r2 = client.post(
        "/api/hardware/sensor-data",
        json={
            "device_id": "ESP32-GATE-01",
            "distance_cm": 40.0,
            "presence_detected": True,
            "timestamp": "1500",
            "device_status": "Online",
        },
    )
    assert r2.status_code == 201
    d2 = r2.get_json()
    assert d2["counted_event"] is False
    assert d2["entrance_events_count"] == 1

    # 6. Simulate tick must skip while real ESP32 hardware is Online
    sim_skip = client.post("/api/hardware/simulate-tick")
    assert sim_skip.status_code == 200
    assert sim_skip.get_json()["skipped"] is True

    # 7. Threshold config updates LED state (1 event > threshold? test threshold=1 -> GREEN; add 2nd event -> RED)
    cfg = client.post("/api/hardware/config", json={"occupancy_threshold": 1, "detection_range_cm": 80, "debounce_seconds": 1})
    assert cfg.status_code == 200
    assert cfg.get_json()["device"]["led_state"] == "GREEN"

    with client.application.app_context():
        dev = HardwareDevice.query.filter_by(device_id="ESP32-GATE-01").first()
        dev.last_event_at = datetime.now() - timedelta(seconds=5)
        db.session.commit()

    r3 = client.post(
        "/api/hardware/sensor-data",
        json={"device_id": "ESP32-GATE-01", "distance_cm": 35.0, "presence_detected": True},
    )
    assert r3.status_code == 201
    assert r3.get_json()["entrance_events_count"] == 2
    assert r3.get_json()["led_state"] == "RED"

    # 8. History endpoint returns stored readings
    hist = client.get("/api/hardware/history?limit=10")
    assert hist.status_code == 200
    assert len(hist.get_json()["readings"]) >= 3

    # 9. Offline detection when device heartbeat ages past timeout
    with client.application.app_context():
        dev = HardwareDevice.query.filter_by(device_id="ESP32-GATE-01").first()
        dev.last_seen_at = datetime.now() - timedelta(seconds=60)
        db.session.commit()

    st_off = client.get("/api/hardware/status")
    assert st_off.status_code == 200
    assert st_off.get_json()["device"]["device_status"] == "Offline"
    assert st_off.get_json()["hardware_connected"] is False
