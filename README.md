# Smart Mall Crowd Monitoring and Staff Optimization System Using AI

A full-stack AI-powered mall operations platform built with **Flask**, **SQLite** (MySQL-compatible via SQLAlchemy), **OpenCV**, **YOLO / HOG Person Detection**, **Scikit-learn**, and **Chart.js**.

---

## 1. Project Overview

SmartMall Analytics monitors customer footfall across mall zones, estimates queue waiting times, forecasts short-term crowd surges using Machine Learning, generates automated congestion alerts, and recommends optimal staff deployment.

**Privacy Guarantee:** The computer vision pipeline performs **anonymous person detection and centroid tracking only**. Facial recognition and individual identity tracking are strictly disabled.

---

## 2. Key Features

- **Command Dashboard:** 4 live KPI cards, switchable footfall timeline (`1h`, `today`, `7d`, `30d`), zone-wise occupancy bars, interactive 2D mall floor-plan density map, recent alerts, and staff deployment summary.
- **Live Crowd Monitoring (Computer Vision):** Supports sample demo CCTV stream, uploaded `.mp4/.avi/.mov` videos, and local webcam (`0`) with bounding boxes, confidence scores, centroid tracking, and virtual entry/exit line counting.
- **Mall Zone Management:** Full CRUD (Add, Edit, Delete), floor & status filtering, capacity & staff overrides, and 24-hour historical trend modal.
- **Crowd Analytics:** 7 interactive Chart.js visualizations (hourly footfall, daily footfall, weekly comparison, zone distribution, peak hours, entry vs exit, occupancy trends) with date/zone filters and analytical insights.
- **AI Crowd Prediction:** Scikit-learn `RandomForestRegressor` trained on historical database records predicting `+15`, `+30`, and `+60` minute crowd counts and risk levels, with an automatic baseline fallback when insufficient history exists.
- **Queue Monitoring & Wait Estimation:** Real-time calculation using:
  `Estimated Wait = (People in Queue / Active Counters) × Avg Service Time`
- **Staff Optimization System:** Dynamic rule-based + predicted-demand allocation engine with "Generate Staff Allocation Plan" and "Apply & Save Plan" persistence.
- **Alerts & Notifications:** Automated `HIGH`, `MEDIUM`, and `LOW` alerts with deduplication, filtering, mark-as-read, resolve, and clear-resolved actions.
- **Reports & Exports:** Daily, weekly, monthly, zone, queue, and staffing reports with **CSV** and **PDF** downloads.
- **Demo Mode & Live Camera Mode:** Transparent mode indicator and one-click simulation tick so all features can be demonstrated without physical CCTV hardware.

---

## 3. Technology Stack

- **Frontend:** HTML5, CSS3, Vanilla JavaScript, Chart.js 4, Bootstrap Icons
- **Backend:** Python 3.12, Flask, Flask-SQLAlchemy, REST APIs
- **AI / Computer Vision:** OpenCV, Ultralytics YOLO (optional when weights exist) with automatic OpenCV HOG + MOG2 Pedestrian fallback, Centroid Tracker, Scikit-learn (`RandomForestRegressor`), Pandas, NumPy
- **Database:** SQLite (`database/smart_mall.db`) — SQLAlchemy URI compatible with MySQL (`PyMySQL`)
- **Reporting:** Python `csv` + `ReportLab` PDF generator

---

## 4. Project Folder Structure

```text
smart-mall-monitoring/
├── app.py
├── config.py
├── requirements.txt
├── README.md
├── ai/
│   ├── person_detection.py
│   ├── crowd_counter.py
│   ├── crowd_prediction.py
│   ├── queue_estimator.py
│   └── staff_optimizer.py
├── database/
│   ├── db.py
│   ├── models.py
│   └── seed.py
├── routes/
│   ├── pages.py
│   ├── dashboard.py
│   ├── zones.py
│   ├── monitoring.py
│   ├── analytics.py
│   ├── prediction.py
│   ├── queues.py
│   ├── staff.py
│   ├── alerts.py
│   ├── reports.py
│   └── settings.py
├── services/
│   ├── alert_engine.py
│   ├── demo_simulator.py
│   └── report_service.py
├── templates/
├── static/
│   ├── css/style.css
│   └── js/
├── uploads/
└── tests/
    └── test_api_and_logic.py
```

---

## 5. Installation Instructions (Windows)

```powershell
cd "C:\Users\OJAS TOKE\.gemini\antigravity\scratch\smart-mall-monitoring"
python -m pip install -r requirements.txt
```

*(Optional)* To enable Ultralytics YOLOv8 instead of the OpenCV HOG fallback:
```powershell
pip install ultralytics
```
Place `yolov8n.pt` inside `ai/weights/yolov8n.pt` (or set the `YOLO_WEIGHTS_PATH` environment variable).

---

## 6. Database Initialization & Seeding

The database (`database/smart_mall.db`) is automatically created and seeded with realistic sample zones, 30 days of historical crowd & entry/exit records, queues, cameras, staff members, and alerts when the application starts. Seeding is idempotent and will not duplicate rows on restart.

For MySQL deployment, set `DATABASE_URL`:
```powershell
$env:DATABASE_URL="mysql+pymysql://user:password@localhost:3306/smart_mall"
```

---

## 7. Running the Application (Windows)

```powershell
cd "C:\Users\OJAS TOKE\.gemini\antigravity\scratch\smart-mall-monitoring"
python app.py
```

Open your browser and visit:
**`http://127.0.0.1:5000`**

---

## 8. Using Demo Mode vs Live CCTV / Video Processing

- **Demo Mode:** Enabled by default (`DEMO MODE` badge in top navbar). Click **Simulate Tick** in the top bar at any time to generate new entry/exit events, update zone densities, recalculate queue wait times, and trigger threshold alerts.
- **Live Monitoring Page (`/monitoring`):**
  - Click **Start Demo Sample Video** to run real OpenCV person detection + centroid tracking + virtual line counting on the bundled `uploads/sample_mall_cctv.mp4` stream.
  - Click **Upload CCTV Video** to process any `.mp4` / `.avi` / `.mov` footage.
  - Click **Start Webcam** to process a connected camera (`Device 0`). If no physical webcam is attached, the system reports the unavailable camera gracefully.

---

## 9. Explanation of AI & ML Modules

1. **Person Detection (`ai/person_detection.py`):** Loads YOLOv8 (`ultralytics`) when installed and weights exist; otherwise automatically uses OpenCV's HOG Pedestrian Detector combined with MOG2 foreground silhouette filtering and Non-Maximum Suppression.
2. **Customer Counting (`ai/crowd_counter.py`):** Uses a `CentroidTracker` to assign temporary anonymous track IDs (`ID#1`, `ID#2`, ...) and prevents double-counting while a visitor remains in frame. Crossings over the virtual horizontal line update Entry and Exit counts.
3. **Crowd Prediction (`ai/crowd_prediction.py`):** Trains a Scikit-learn `RandomForestRegressor` on historical `CrowdRecord` rows using features: `zone_id`, `max_capacity`, `hour`, `minute`, `day_of_week`, `is_weekend`, and `prev_occupancy`. Falls back to a clearly labeled heuristic baseline if fewer than 50 records exist.
4. **Queue Estimator (`ai/queue_estimator.py`):** Computes wait time as `(people_in_queue / active_counters) * avg_service_time_min`.
5. **Staff Optimizer (`ai/staff_optimizer.py`):** Blends current occupancy (60%) and 30-min predicted occupancy (40%) against the configured staffing ratio (`1 : N` visitors) and zone density thresholds to recommend optimal staff allocation.

---

## 10. Running Automated Tests

```powershell
cd "C:\Users\OJAS TOKE\.gemini\antigravity\scratch\smart-mall-monitoring"
pytest -v
```
