import time
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error

from database.db import db
from database.models import CrowdRecord, CrowdPrediction, MallZone
from database.seed import get_thresholds


class CrowdPredictor:
    """
    AI-based Crowd Prediction module using Scikit-learn RandomForestRegressor.
    Caches trained model across requests for fast page loads and falls back
    cleanly to a clearly labeled baseline heuristic when insufficient history exists.
    """

    MIN_TRAINING_ROWS = 50
    CACHE_TTL_SECONDS = 300

    def __init__(self):
        self.model = None
        self.model_label = "Baseline Heuristic (Insufficient historical data)"
        self.is_trained_ml = False
        self.validation_mae = None
        self.training_samples = 0
        self._last_trained_at = 0.0
        self._cached_db_uri = None

    def _build_dataframe(self):
        records = (
            db.session.query(
                CrowdRecord.zone_id, CrowdRecord.occupancy_count, CrowdRecord.recorded_at
            )
            .order_by(CrowdRecord.recorded_at.asc())
            .all()
        )
        if not records:
            return pd.DataFrame()

        zone_caps = {
            zid: cap for zid, cap in db.session.query(MallZone.id, MallZone.max_capacity).all()
        }
        rows = []
        for zid, occupancy_count, dt in records:
            cap = zone_caps.get(zid)
            if cap is None:
                continue
            rows.append(
                {
                    "zone_id": zid,
                    "max_capacity": cap,
                    "hour": dt.hour,
                    "minute": dt.minute,
                    "day_of_week": dt.weekday(),
                    "is_weekend": 1 if dt.weekday() >= 4 else 0,
                    "occupancy_count": occupancy_count,
                    "recorded_at": dt,
                }
            )
        df = pd.DataFrame(rows)
        if df.empty:
            return df
        df = df.sort_values(["zone_id", "recorded_at"]).reset_index(drop=True)
        df["prev_occupancy"] = (
            df.groupby("zone_id")["occupancy_count"].shift(1).fillna(df["occupancy_count"])
        )
        return df

    def train(self, force=False):
        current_uri = str(db.engine.url)
        current_count = CrowdRecord.query.count()
        cache_valid = (
            not force
            and self.model is not None
            and self._cached_db_uri == current_uri
            and abs(current_count - self.training_samples) < 25
            and (time.time() - self._last_trained_at) < self.CACHE_TTL_SECONDS
        )
        if cache_valid:
            return self.is_trained_ml

        df = self._build_dataframe()
        if len(df) < self.MIN_TRAINING_ROWS:
            self.model = None
            self.is_trained_ml = False
            self.training_samples = len(df)
            self.validation_mae = None
            self._cached_db_uri = current_uri
            self._last_trained_at = time.time()
            self.model_label = (
                f"Baseline Heuristic (only {len(df)} records; needs >= {self.MIN_TRAINING_ROWS})"
            )
            return False

        features = [
            "zone_id",
            "max_capacity",
            "hour",
            "minute",
            "day_of_week",
            "is_weekend",
            "prev_occupancy",
        ]
        X = df[features].values
        y = df["occupancy_count"].values

        split_idx = int(len(df) * 0.8)
        X_train, X_test = X[:split_idx], X[split_idx:]
        y_train, y_test = y[:split_idx], y[split_idx:]

        model = RandomForestRegressor(
            n_estimators=60, max_depth=10, random_state=42, n_jobs=1
        )
        model.fit(X_train, y_train)

        if len(X_test) > 0:
            preds = model.predict(X_test)
            self.validation_mae = round(float(mean_absolute_error(y_test, preds)), 2)

        # Retrain on full historical set for latest horizon forecasts
        model.fit(X, y)
        self.model = model
        self.is_trained_ml = True
        self.training_samples = len(df)
        self._cached_db_uri = current_uri
        self._last_trained_at = time.time()
        self.model_label = "Scikit-learn RandomForestRegressor (Trained on Historical DB)"
        return True

    def _predict_single(self, zone, target_dt, prev_occ):
        if self.is_trained_ml and self.model is not None:
            feat = np.array(
                [
                    [
                        zone.id,
                        zone.max_capacity,
                        target_dt.hour,
                        target_dt.minute,
                        target_dt.weekday(),
                        1 if target_dt.weekday() >= 4 else 0,
                        prev_occ,
                    ]
                ]
            )
            raw_pred = float(self.model.predict(feat)[0])
            # Smooth blend with current trajectory for realistic short-term continuity
            blended = 0.72 * raw_pred + 0.28 * prev_occ
            return int(max(2, min(zone.max_capacity, round(blended))))

        # Clearly labeled baseline heuristic when insufficient history
        hour_bias = 1.08 if 12 <= target_dt.hour <= 20 else 0.90
        return int(max(2, min(zone.max_capacity, round(prev_occ * hour_bias))))

    def _risk_level(self, pct, thresholds):
        if pct >= thresholds["critical"]:
            return "Critical"
        if pct >= thresholds["high"]:
            return "High"
        if pct >= thresholds["moderate"]:
            return "Moderate"
        return "Low"

    def generate_predictions(self, persist=True, zone_id=None, force_retrain=False):
        """Train (or use cached) model and generate 15, 30, and 60 minute predictions."""
        self.train(force=force_retrain)
        thresholds = get_thresholds()
        now = datetime.now()
        horizons = [15, 30, 60]

        query = MallZone.query.order_by(MallZone.id)
        if zone_id:
            query = query.filter_by(id=zone_id)
        zones = query.all()

        if persist:
            CrowdPrediction.query.delete()

        zone_forecasts = []
        mall_totals_by_horizon = {h: 0 for h in horizons}
        total_capacity = sum(z.max_capacity for z in zones) or 1

        for z in zones:
            prev_occ = z.current_occupancy
            z_preds = {}
            for h in horizons:
                target_dt = now + timedelta(minutes=h)
                pred_count = self._predict_single(z, target_dt, prev_occ)
                pred_pct = round((pred_count / max(1, z.max_capacity)) * 100, 1)
                risk = self._risk_level(pred_pct, thresholds)
                prev_occ = pred_count
                mall_totals_by_horizon[h] += pred_count
                z_preds[h] = {
                    "predicted_count": pred_count,
                    "predicted_pct": pred_pct,
                    "risk_level": risk,
                    "target_time": target_dt.strftime("%H:%M"),
                }
                if persist:
                    db.session.add(
                        CrowdPrediction(
                            zone_id=z.id,
                            horizon_minutes=h,
                            predicted_count=pred_count,
                            predicted_pct=pred_pct,
                            risk_level=risk,
                            model_used=self.model_label,
                            confidence_note=(
                                f"Validation MAE: {self.validation_mae} persons"
                                if self.validation_mae is not None
                                else "Heuristic baseline"
                            ),
                            target_time=target_dt,
                        )
                    )

            delta_30 = z_preds[30]["predicted_count"] - z.current_occupancy
            zone_forecasts.append(
                {
                    "zone_id": z.id,
                    "zone_name": z.name,
                    "current_occupancy": z.current_occupancy,
                    "max_capacity": z.max_capacity,
                    "current_pct": z.occupancy_pct,
                    "delta_30": delta_30,
                    "horizons": z_preds,
                }
            )

        horizon_cards = []
        for h in horizons:
            total_pred = mall_totals_by_horizon[h]
            pct = round((total_pred / total_capacity) * 100, 1)
            risk = self._risk_level(pct, thresholds)
            target_dt = now + timedelta(minutes=h)
            horizon_cards.append(
                {
                    "horizon_minutes": h,
                    "predicted_count": total_pred,
                    "predicted_pct": pct,
                    "risk_level": risk,
                    "target_time": target_dt.strftime("%H:%M"),
                }
            )
            if persist and not zone_id:
                db.session.add(
                    CrowdPrediction(
                        zone_id=None,
                        horizon_minutes=h,
                        predicted_count=total_pred,
                        predicted_pct=pct,
                        risk_level=risk,
                        model_used=self.model_label,
                        confidence_note=f"Trained on {self.training_samples} historical records",
                        target_time=target_dt,
                    )
                )

        if persist:
            db.session.commit()

        # Build timeline chart data (last 6 historical points + Now + 15/30/60 min)
        chart_data = self._build_prediction_chart(zones, horizon_cards, now)
        insights = self._build_insights(zone_forecasts, horizon_cards, thresholds)

        busiest_zone = max(
            zone_forecasts, key=lambda x: x["horizons"][30]["predicted_pct"], default=None
        )
        max_risk = horizon_cards[1]["risk_level"] if len(horizon_cards) > 1 else "Low"
        prep_time = "5 min (Immediate)" if max_risk == "Critical" else (
            "15 min" if max_risk == "High" else "30+ min (Standard)"
        )

        return {
            "model_used": self.model_label,
            "is_trained_ml": self.is_trained_ml,
            "training_samples": self.training_samples,
            "validation_mae": self.validation_mae,
            "generated_at": now.isoformat(),
            "current_total": sum(z.current_occupancy for z in zones),
            "total_capacity": total_capacity,
            "horizon_cards": horizon_cards,
            "busiest_zone": busiest_zone["zone_name"] if busiest_zone else "N/A",
            "busiest_zone_pct": busiest_zone["horizons"][30]["predicted_pct"] if busiest_zone else 0,
            "congestion_risk": max_risk,
            "recommended_prep_time": prep_time,
            "zone_forecasts": zone_forecasts,
            "chart": chart_data,
            "insights": insights,
        }

    def _build_prediction_chart(self, zones, horizon_cards, now):
        zone_ids = [z.id for z in zones]
        cutoff = now - timedelta(hours=3)
        recent = (
            db.session.query(CrowdRecord.occupancy_count, CrowdRecord.recorded_at)
            .filter(
                CrowdRecord.zone_id.in_(zone_ids),
                CrowdRecord.recorded_at >= cutoff,
            )
            .order_by(CrowdRecord.recorded_at.asc())
            .all()
        )

        buckets = {}
        for occupancy_count, recorded_at in recent:
            label = recorded_at.strftime("%H:%M")
            buckets.setdefault(label, 0)
            buckets[label] += occupancy_count

        hist_labels = list(buckets.keys())[-6:]
        hist_values = [buckets[k] for k in hist_labels]

        now_label = now.strftime("%H:%M (Now)")
        current_total = sum(z.current_occupancy for z in zones)

        labels = hist_labels + [now_label] + [f"+{c['horizon_minutes']}m ({c['target_time']})" for c in horizon_cards]
        actual_series = hist_values + [current_total] + [None for _ in horizon_cards]
        predicted_series = [None for _ in hist_values] + [current_total] + [
            c["predicted_count"] for c in horizon_cards
        ]

        return {
            "labels": labels,
            "actual": actual_series,
            "predicted": predicted_series,
        }

    def _build_insights(self, zone_forecasts, horizon_cards, thresholds):
        insights = []
        for zf in sorted(zone_forecasts, key=lambda x: x["horizons"][30]["predicted_pct"], reverse=True):
            pct30 = zf["horizons"][30]["predicted_pct"]
            delta = zf["delta_30"]
            if pct30 >= thresholds["critical"]:
                insights.append(
                    f"{zf['zone_name']} is predicted to reach critical congestion ({pct30}%) within 30 minutes."
                )
            elif delta >= 8:
                insights.append(
                    f"{zf['zone_name']} crowd is expected to increase (+{delta} visitors) in the next 30 minutes."
                )
            elif pct30 >= thresholds["high"]:
                insights.append(
                    f"{zf['zone_name']} is likely to experience high traffic ({pct30}% capacity)."
                )

        if not insights:
            insights.append("All monitored mall zones are projected to remain within normal operating thresholds.")

        if horizon_cards:
            c30 = horizon_cards[1] if len(horizon_cards) > 1 else horizon_cards[0]
            insights.append(
                f"Overall mall occupancy in {c30['horizon_minutes']} min is forecast at {c30['predicted_count']} visitors ({c30['predicted_pct']}% capacity, {c30['risk_level']} risk)."
            )
        return insights[:5]
