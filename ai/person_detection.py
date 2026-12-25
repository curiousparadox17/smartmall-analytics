import os
import cv2
import numpy as np


class PersonDetector:
    """
    Anonymous person detector (no facial recognition or identity tracking).
    Uses Ultralytics YOLOv8 when package + weights are present, and falls back
    gracefully to OpenCV HOG Pedestrian Detector + foreground motion verification.
    """

    def __init__(self, weights_path=None, conf_threshold=0.4):
        self.weights_path = weights_path
        self.conf_threshold = conf_threshold
        self.yolo_model = None
        self.is_yolo_active = False
        self.engine_name = "OpenCV Motion & Silhouette Detector (YOLO weights unavailable)"
        self.privacy_mode = "anonymous_detection_only"

        self._hog = None
        if hasattr(cv2, "HOGDescriptor"):
            self._hog = cv2.HOGDescriptor()
            self._hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            self.engine_name = "OpenCV HOG + Motion Detector (YOLO weights unavailable)"

        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=180, varThreshold=36, detectShadows=False
        )

        self._try_load_yolo()

    def _try_load_yolo(self):
        if not self.weights_path or not os.path.exists(self.weights_path):
            return
        try:
            from ultralytics import YOLO  # type: ignore

            self.yolo_model = YOLO(self.weights_path)
            self.is_yolo_active = True
            self.engine_name = f"YOLOv8 ({os.path.basename(self.weights_path)})"
        except Exception:
            self.yolo_model = None
            self.is_yolo_active = False

    def reset_background(self):
        self._bg_subtractor = cv2.createBackgroundSubtractorMOG2(
            history=180, varThreshold=36, detectShadows=False
        )

    def detect(self, frame):
        """
        Detect anonymous persons in a BGR frame.
        Returns list of dicts: {bbox: (x1, y1, x2, y2), confidence: float, centroid: (cx, cy)}
        """
        if frame is None or frame.size == 0:
            return []

        if self.is_yolo_active and self.yolo_model is not None:
            return self._detect_yolo(frame)
        return self._detect_opencv(frame)

    def _detect_yolo(self, frame):
        detections = []
        results = self.yolo_model.predict(
            frame, conf=self.conf_threshold, classes=[0], verbose=False
        )
        for result in results:
            if result.boxes is None:
                continue
            for box in result.boxes:
                x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                conf = float(box.conf[0].item())
                cx = int((x1 + x2) / 2)
                cy = int((y1 + y2) / 2)
                detections.append(
                    {
                        "bbox": (x1, y1, x2, y2),
                        "confidence": round(conf, 2),
                        "centroid": (cx, cy),
                    }
                )
        return detections

    def _detect_opencv(self, frame):
        """
        Combines OpenCV HOG Pedestrian Detector with MOG2 foreground contour detection
        (merged via NMS) so both real CCTV footage and synthetic demo streams work reliably.
        """
        h, w = frame.shape[:2]
        boxes = []
        scores = []

        # 1. OpenCV HOG People Detector (if available in installed OpenCV build)
        if self._hog is not None:
            scale = 1.0
            proc = frame
            if w > 640:
                scale = 640.0 / w
                proc = cv2.resize(frame, (640, int(h * scale)))

            rects, weights = self._hog.detectMultiScale(
                proc, winStride=(8, 8), padding=(8, 8), scale=1.05
            )
            for (x, y, rw, rh), weight in zip(rects, weights):
                conf = float(min(0.96, max(0.35, 0.45 + float(weight) * 0.25)))
                if conf < self.conf_threshold:
                    continue
                x1 = int(x / scale)
                y1 = int(y / scale)
                x2 = int((x + rw) / scale)
                y2 = int((y + rh) / scale)
                boxes.append([x1, y1, x2 - x1, y2 - y1])
                scores.append(conf)

        # 2. Foreground silhouette detector for moving pedestrians missed by HOG
        fg_mask = self._bg_subtractor.apply(frame)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_OPEN, kernel)
        fg_mask = cv2.dilate(fg_mask, kernel, iterations=2)

        contours, _ = cv2.findContours(
            fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )
        for cnt in contours:
            area = cv2.contourArea(cnt)
            if area < 900 or area > (h * w * 0.35):
                continue
            x, y, cw, ch = cv2.boundingRect(cnt)
            aspect = ch / max(1, cw)
            if 0.9 <= aspect <= 4.2:
                conf = round(min(0.91, 0.58 + (area / 12000.0) * 0.25), 2)
                boxes.append([x, y, cw, ch])
                scores.append(conf)

        if not boxes:
            return []

        indices = cv2.dnn.NMSBoxes(boxes, scores, self.conf_threshold, 0.35)
        detections = []
        if len(indices) > 0:
            for idx in np.array(indices).flatten():
                x, y, bw, bh = boxes[idx]
                x1, y1 = max(0, x), max(0, y)
                x2, y2 = min(w - 1, x + bw), min(h - 1, y + bh)
                cx = int((x1 + x2) / 2)
                cy = int((y1 + y2) / 2)
                detections.append(
                    {
                        "bbox": (x1, y1, x2, y2),
                        "confidence": round(float(scores[idx]), 2),
                        "centroid": (cx, cy),
                    }
                )
        return detections
