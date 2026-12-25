import math
from database.db import db
from database.models import MallZone, StaffMember, StaffAllocation, CrowdPrediction
from database.seed import get_thresholds


class StaffOptimizer:
    """
    Dynamic rule-based + predictive-demand staff optimization engine.
    Computes optimal staffing per zone using current occupancy, predicted 30-min demand,
    zone capacity, minimum safety staffing, and configured customer-to-staff ratio.
    """

    @classmethod
    def compute_recommendations(cls):
        thresholds = get_thresholds()
        staff_ratio = thresholds["staff_ratio"]
        zones = MallZone.query.order_by(MallZone.id).all()

        # Look up latest 30-min predictions per zone if available
        preds_30 = {
            p.zone_id: p
            for p in CrowdPrediction.query.filter_by(horizon_minutes=30)
            .order_by(CrowdPrediction.created_at.desc())
            .all()
            if p.zone_id is not None
        }

        total_staff_available = StaffMember.query.count()
        total_deployed = sum(z.assigned_staff for z in zones)

        recommendations = []
        total_recommended = 0
        shortage_zones = []

        for z in zones:
            pred = preds_30.get(z.id)
            predicted_occ = pred.predicted_count if pred else z.current_occupancy
            effective_demand = max(z.current_occupancy, int(round(0.6 * z.current_occupancy + 0.4 * predicted_occ)))
            pct = z.occupancy_pct
            status = z.get_status(
                thresholds["moderate"], thresholds["high"], thresholds["critical"]
            )

            # Base staff from configured ratio
            base_needed = math.ceil(effective_demand / max(5, staff_ratio))

            # Density multiplier rules
            if pct >= thresholds["critical"]:
                recommended = max(z.min_staff + 3, base_needed + 2)
                priority = "Critical"
                reason = f"Critical density ({pct}%) & high expected demand ({effective_demand} visitors)."
            elif pct >= thresholds["high"]:
                recommended = max(z.min_staff + 2, base_needed + 1)
                priority = "High"
                reason = f"High occupancy ({pct}%) requires surge staffing buffer."
            elif pct >= thresholds["moderate"]:
                recommended = max(z.min_staff + 1, base_needed)
                priority = "Moderate"
                reason = f"Moderate traffic ({pct}%); standard active coverage."
            else:
                recommended = max(z.min_staff, base_needed)
                priority = "Low"
                reason = f"Low crowd density ({pct}%); minimum safe coverage sufficient."

            delta = recommended - z.assigned_staff
            if delta >= 2:
                action = f"Urgent +{delta} Staff"
            elif delta > 0:
                action = f"Increase (+{delta})"
            elif delta < 0:
                action = f"Reassign ({delta})"
            else:
                action = "Maintain"

            if delta > 0:
                shortage_zones.append(z.name)

            total_recommended += recommended
            recommendations.append(
                {
                    "zone_id": z.id,
                    "zone_name": z.name,
                    "floor_label": z.to_dict()["floor_label"],
                    "current_occupancy": z.current_occupancy,
                    "max_capacity": z.max_capacity,
                    "occupancy_pct": pct,
                    "predicted_30m": predicted_occ,
                    "status": status,
                    "current_staff": z.assigned_staff,
                    "min_staff": z.min_staff,
                    "recommended_staff": recommended,
                    "delta": delta,
                    "action": action,
                    "priority": priority,
                    "reason": reason,
                }
            )

        additional_required = max(0, total_recommended - total_deployed)
        standby_available = max(0, total_staff_available - total_deployed)
        unmet_shortage = max(0, total_recommended - total_staff_available)

        return {
            "algorithm": "Rule-Based & Demand-Weighted Staff Optimization",
            "staff_ratio": staff_ratio,
            "total_available_staff": total_staff_available,
            "total_deployed_staff": total_deployed,
            "total_recommended_staff": total_recommended,
            "additional_staff_required": additional_required,
            "standby_reserve": standby_available,
            "unmet_shortage": unmet_shortage,
            "shortage_zones": shortage_zones,
            "recommendations": recommendations,
        }

    @classmethod
    def apply_recommendations(cls):
        """Apply recommended allocation respecting available staff pool and log to DB."""
        plan = cls.compute_recommendations()
        recs = plan["recommendations"]
        total_available = plan["total_available_staff"]

        # Scale down proportionally only if total recommended exceeds total staff pool
        total_rec = sum(r["recommended_staff"] for r in recs)
        assigned_map = {}
        if total_rec <= total_available:
            for r in recs:
                assigned_map[r["zone_id"]] = r["recommended_staff"]
        else:
            # Allocate min_staff first, then distribute remaining by priority weight
            remaining = total_available
            for r in recs:
                assigned_map[r["zone_id"]] = min(r["min_staff"], remaining)
                remaining = max(0, remaining - assigned_map[r["zone_id"]])

            # Sort by deficit descending
            ordered = sorted(recs, key=lambda x: (x["occupancy_pct"], x["recommended_staff"]), reverse=True)
            while remaining > 0:
                progressed = False
                for r in ordered:
                    zid = r["zone_id"]
                    if assigned_map[zid] < r["recommended_staff"] and remaining > 0:
                        assigned_map[zid] += 1
                        remaining -= 1
                        progressed = True
                if not progressed:
                    break

        applied_logs = []
        for r in recs:
            zone = db.session.get(MallZone, r["zone_id"])
            if not zone:
                continue
            prev_staff = zone.assigned_staff
            new_staff = assigned_map.get(zone.id, prev_staff)
            zone.assigned_staff = new_staff

            alloc = StaffAllocation(
                zone_id=zone.id,
                previous_staff=prev_staff,
                recommended_staff=r["recommended_staff"],
                applied_staff=new_staff,
                action=r["action"],
                reason=r["reason"],
                applied=True,
            )
            db.session.add(alloc)
            applied_logs.append(alloc)

        db.session.flush()

        # Sync StaffMember assignments cleanly
        all_staff = StaffMember.query.order_by(StaffMember.id).all()
        staff_idx = 0
        for zone in MallZone.query.order_by(MallZone.id).all():
            needed = zone.assigned_staff
            for _ in range(needed):
                if staff_idx < len(all_staff):
                    all_staff[staff_idx].assigned_zone_id = zone.id
                    all_staff[staff_idx].status = "On Duty"
                    staff_idx += 1
        while staff_idx < len(all_staff):
            all_staff[staff_idx].assigned_zone_id = None
            all_staff[staff_idx].status = "Standby"
            staff_idx += 1

        db.session.commit()
        return {
            "status": "applied",
            "applied_count": len(applied_logs),
            "updated_plan": cls.compute_recommendations(),
        }
