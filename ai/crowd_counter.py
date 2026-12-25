import math
import os
import threading
import time
from collections import deque

import cv2
import numpy as np

from ai.person_detection import PersonDetector


class CentroidTracker:
    """Anonymous centroid tracker to prevent repeated counting of the same person."""

    def __init__(self, max_disappeared=18, max_distance=75):
        self.next_object_id = 1
        self.objects = {}  # id -> (cx, cy)
        self.prev_objects = {}  # id -> previous (cx, cy)
        self.disappeared = {}
        self.counted_direction = {}  # id -> "entry" | "exit"
        self.max_disappeared = max_disappeared
        self.max_distance = max_distance

    def reset(self):
        self.next_object_id = 1
        self.objects.clear()
        self.prev_objects.clear()
        self.disappeared.clear()
        self.counted_direction.clear()

    def _register(self, centroid):
        oid = self.next_object_id
        self.objects[oid] = centroid
        self.prev_objects[oid] = centroid
        self.disappeared[oid] = 0
        self.next_object_id += 1

    def _deregister(self, oid):
        self.objects.pop(oid, None)
        self.prev_objects.pop(oid, None)
        self.disappeared.pop(oid, None)
        self.counted_direction.pop(oid, None)

    def update(self, centroids):
        if len(centroids) == 0:
            for oid in list(self.disappeared.keys()):
                self.disappeared[oid] += 1
                if self.disappeared[oid] > self.max_disappeared:
                    self._deregister(oid)
            return self.objects

        if len(self.objects) == 0:
            for c in centroids:
                self._register(c)
            return self.objects

        object_ids = list(self.objects.keys())
        object_centroids = list(self.objects.values())

        # Compute pairwise Euclidean distance matrix
        used_rows = set()
        used_cols = set()
        pairs = []
        for r, oc in enumerate(object_centroids):
            for c, nc in enumerate(centroids):
                dist = math.hypot(oc[0] - nc[0], oc[1] - nc[1])
                pairs.append((dist, r, c))
        pairs.sort(key=lambda x: x[0])

        for dist, r, c in pairs:
            if r in used_rows or c in used_cols:
                continue
            if dist > self.max_distance:
                continue
            oid = object_ids[r]
            self.prev_objects[oid] = self.objects[oid]
            self.objects[oid] = centroids[c]
            self.disappeared[oid] = 0
            used_rows.add(r)
            used_cols.add(c)

        for r in range(len(object_centroids)):
            if r not in used_rows:
                oid = object_ids[r]
                self.disappeared[oid] += 1
                if self.disappeared[oid] > self.max_disappeared:
                    self._deregister(oid)

        for c in range(len(centroids)):
            if c not in used_cols:
                self._register(centroids[c])

        return self.objects


def ensure_sample_video(output_path):
    """
    Generate a synthetic mall entrance CCTV sample video using OpenCV if absent.
    Contains moving anonymous human figures crossing a concourse so OpenCV detection
    and centroid tracking work out-of-the-box without external video downloads.
    """
    if os.path.exists(output_path) and os.path.getsize(output_path) > 10_000:
        return output_path

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    width, height = 640, 360
    fps = 15
    total_frames = fps * 14  # 14-second loop

    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(output_path, fourcc, fps, (width, height))

    # Define synthetic pedestrians: (start_x, start_y, vx, vy, color)
    pedestrians = [
        (110, 40, 0.7, 2.2, (55, 75, 115)),
        (230, 320, 0.3, -2.1, (85, 65, 95)),
        (360, 50, -0.4, 2.0, (45, 95, 95)),
        (480, 330, -0.6, -1.9, (95, 70, 60)),
        (170, 290, 0.9, -1.7, (70, 90, 120)),
        (420, 20, -0.3, 2.4, (65, 65, 110)),
        (540, 120, -1.3, 1.4, (80, 80, 75)),
    ]

    for f in range(total_frames):
        frame = np.full((height, width, 3), (226, 232, 240), dtype=np.uint8)
        # Mall floor perspective tiles
        for gx in range(0, width, 64):
            cv2.line(frame, (gx, 0), (gx, height), (208, 216, 226), 1)
        for gy in range(0, height, 45):
            cv2.line(frame, (0, gy), (width, gy), (208, 216, 226), 1)

        # Entrance corridor walls
        cv2.rectangle(frame, (0, 0), (45, height), (148, 163, 184), -1)
        cv2.rectangle(frame, (width - 45, 0), (width, height), (148, 163, 184), -1)

        for idx, (sx, sy, vx, vy, col) in enumerate(pedestrians):
            t = (f + idx * 17) % total_frames
            px = int((sx + vx * t) % (width - 130) + 65)
            py = int((sy + vy * t) % (height - 70) + 35)
            bob = int(3 * math.sin(f * 0.45 + idx))

            # Draw human silhouette (head, shoulders/torso, legs)
            cv2.circle(frame, (px, py - 24 + bob), 10, (70, 60, 55), -1)  # head
            cv2.rectangle(frame, (px - 14, py - 12 + bob), (px + 14, py + 20 + bob), col, -1)  # torso
            cv2.rectangle(frame, (px - 11, py + 20 + bob), (px - 2, py + 44 + bob), (45, 55, 72), -1)  # left leg
            cv2.rectangle(frame, (px + 2, py + 20 + bob), (px + 11, py + 44 + bob), (45, 55, 72), -1)  # right leg

        writer.write(frame)

    writer.release()
    return output_path


class CrowdMonitoringSession:
    """Manages active video capture, CV inference, tracking, and live MJPEG rendering."""

    def __init__(self, weights_path=None, sample_video_path=None):
        self.detector = PersonDetector(weights_path=weights_path, conf_threshold=0.4)
        self.tracker = CentroidTracker(max_disappeared=15, max_distance=80)
        self.sample_video_path = sample_video_path

        self._lock = threading.Lock()
        self._thread = None
        self._running = False
        self._capture = None

        self.mode = "DEMO MODE"  # DEMO MODE | LIVE CAMERA MODE
        self.source_type = "sample"  # sample | uploaded | webcam
        self.source_label = "Sample Mall Concourse Demo Video"
        self.processing_status = "Standby"
        self.camera_available = True
        self.last_error = None

        self.current_detected = 0
        self.entry_count = 0
        self.exit_count = 0
        self.occupancy_history = deque(maxlen=60)
        self.latest_jpeg = None

    def start(self, source_type="sample", source_path=None):
        self.stop()

        with self._lock:
            self.tracker.reset()
            self.detector.reset_background()
            self.current_detected = 0
            self.entry_count = 0
            self.exit_count = 0
            self.occupancy_history.clear()
            self.last_error = None
            self.source_type = source_type

            if source_type == "webcam":
                cap = cv2.VideoCapture(0)
                if not cap.isOpened():
                    cap.release()
                    self.camera_available = False
                    self.processing_status = "Webcam Unavailable"
                    self.last_error = (
                        "No physical webcam detected (index 0). Use Sample Demo Video or upload an MP4 CCTV clip."
                    )
                    self.mode = "DEMO MODE"
                    return False, self.last_error
                self._capture = cap
                self.mode = "LIVE CAMERA MODE"
                self.source_label = "Live Local Webcam (Device 0)"
                self.camera_available = True

            elif source_type == "uploaded" and source_path and os.path.exists(source_path):
                cap = cv2.VideoCapture(source_path)
                if not cap.isOpened():
                    cap.release()
                    self.processing_status = "Video Open Error"
                    self.last_error = "Could not open uploaded video file with OpenCV."
                    return False, self.last_error
                self._capture = cap
                self.mode = "LIVE CAMERA MODE"
                self.source_label = f"Uploaded CCTV Video: {os.path.basename(source_path)}"
                self.camera_available = True

            else:
                sample_path = ensure_sample_video(self.sample_video_path)
                cap = cv2.VideoCapture(sample_path)
                if not cap.isOpened():
                    cap.release()
                    self.processing_status = "Sample Video Error"
                    self.last_error = "Could not initialize OpenCV sample video stream."
                    return False, self.last_error
                self._capture = cap
                self.mode = "DEMO MODE"
                self.source_label = "Simulated Mall CCTV Sample Stream (OpenCV)"
                self.camera_available = True

            self._running = True
            self.processing_status = "Processing Frames"
            self._thread = threading.Thread(target=self._process_loop, daemon=True)
            self._thread.start()
            return True, f"Monitoring started ({self.source_label})"

    def stop(self):
        with self._lock:
            self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        with self._lock:
            if self._capture is not None:
                self._capture.release()
                self._capture = None
            self.processing_status = "Stopped"
            self.current_detected = 0

    def _process_loop(self):
        while True:
            with self._lock:
                if not self._running or self._capture is None:
                    break
                cap = self._capture
                source_type = self.source_type
                mode = self.mode

            ok, frame = cap.read()
            if not ok:
                if source_type in ("sample", "uploaded"):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self.tracker.reset()
                    continue
                else:
                    with self._lock:
                        self.processing_status = "Stream Ended"
                        self._running = False
                    break

            frame = cv2.resize(frame, (640, 360))
            detections = self.detector.detect(frame)
            centroids = [d["centroid"] for d in detections]
            tracked = self.tracker.update(centroids)

            h, w = frame.shape[:2]
            line_y = int(h * 0.54)

            # Virtual counting line crossings
            for oid, (cx, cy) in tracked.items():
                prev_c = self.tracker.prev_objects.get(oid, (cx, cy))
                prev_y = prev_c[1]
                last_dir = self.tracker.counted_direction.get(oid)
                if prev_y < line_y <= cy and last_dir != "entry":
                    with self._lock:
                        self.entry_count += 1
                    self.tracker.counted_direction[oid] = "entry"
                elif prev_y > line_y >= cy and last_dir != "exit":
                    with self._lock:
                        self.exit_count += 1
                    self.tracker.counted_direction[oid] = "exit"

            # Draw virtual entry/exit line
            cv2.line(frame, (0, line_y), (w, line_y), (245, 158, 11), 2)
            cv2.putText(
                frame,
                "VIRTUAL ENTRY / EXIT LINE",
                (12, line_y - 8),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.48,
                (245, 158, 11),
                2,
            )

            # Draw bounding boxes & confidence
            for d in detections:
                x1, y1, x2, y2 = d["bbox"]
                conf = d["confidence"]
                cv2.rectangle(frame, (x1, y1), (x2, y2), (16, 185, 129), 2)
                label = f"Person {int(conf * 100)}%"
                cv2.rectangle(frame, (x1, max(0, y1 - 20)), (x1 + 108, y1), (16, 185, 129), -1)
                cv2.putText(
                    frame,
                    label,
                    (x1 + 4, max(14, y1 - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.45,
                    (255, 255, 255),
                    1,
                )

            # Draw anonymous track IDs
            for oid, (cx, cy) in tracked.items():
                if self.tracker.disappeared.get(oid, 0) == 0:
                    cv2.circle(frame, (cx, cy), 4, (6, 182, 212), -1)
                    cv2.putText(
                        frame,
                        f"ID#{oid}",
                        (cx + 6, cy + 4),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.4,
                        (6, 182, 212),
                        1,
                    )

            # HUD Banner
            cv2.rectangle(frame, (0, 0), (w, 32), (15, 23, 42), -1)
            hud_text = (
                f"{mode} | Detected: {len(detections)} | In: {self.entry_count} | "
                f"Out: {self.exit_count} | Anonymous Only"
            )
            cv2.putText(
                frame, hud_text, (10, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (248, 250, 252), 1
            )

            _, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            with self._lock:
                self.current_detected = len(detections)
                self.occupancy_history.append(len(detections))
                self.latest_jpeg = jpeg.tobytes()

            time.sleep(0.07)

    def get_placeholder_jpeg(self):
        """Render clean status frame when stream is stopped."""
        canvas = np.full((360, 640, 3), (15, 23, 42), dtype=np.uint8)
        cv2.putText(
            canvas,
            "SmartMall Vision Pipeline - Standby",
            (130, 155),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (56, 189, 248),
            2,
        )
        cv2.putText(
            canvas,
            "Select Demo Video, Upload CCTV Video, or Start Webcam",
            (95, 195),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.52,
            (203, 213, 225),
            1,
        )
        cv2.putText(
            canvas,
            "Privacy: Anonymous person counting only (No facial recognition)",
            (85, 230),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.46,
            (148, 163, 184),
            1,
        )
        _, jpeg = cv2.imencode(".jpg", canvas)
        return jpeg.tobytes()

    def get_latest_jpeg(self):
        with self._lock:
            if self._running and self.latest_jpeg is not None:
                return self.latest_jpeg
        return self.get_placeholder_jpeg()

    def get_stats(self):
        with self._lock:
            avg_occ = (
                round(sum(self.occupancy_history) / len(self.occupancy_history), 1)
                if self.occupancy_history
                else 0.0
            )
            return {
                "running": self._running,
                "mode": self.mode,
                "source_type": self.source_type,
                "source_label": self.source_label,
                "detector_engine": self.detector.engine_name,
                "is_yolo_active": self.detector.is_yolo_active,
                "current_detected": self.current_detected,
                "entry_count": self.entry_count,
                "exit_count": self.exit_count,
                "net_occupancy": max(0, self.entry_count - self.exit_count),
                "avg_occupancy": avg_occ,
                "processing_status": self.processing_status,
                "camera_available": self.camera_available,
                "last_error": self.last_error,
                "privacy_notice": "Anonymous human detection & centroid tracking only. Facial recognition is strictly disabled.",
            }
