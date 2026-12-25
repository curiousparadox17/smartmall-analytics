from flask import Blueprint, jsonify
from database.models import StaffMember, StaffAllocation
from ai.staff_optimizer import StaffOptimizer
from services.alert_engine import AlertEngine

staff_bp = Blueprint("staff", __name__)


@staff_bp.route("/api/staff", methods=["GET"])
def get_staff():
    members = [m.to_dict() for m in StaffMember.query.order_by(StaffMember.id).all()]
    history = [
        h.to_dict()
        for h in StaffAllocation.query.order_by(StaffAllocation.created_at.desc()).limit(15).all()
    ]
    plan = StaffOptimizer.compute_recommendations()
    return jsonify({
        "members": members,
        "allocation_history": history,
        "summary": {
            "total_available_staff": plan["total_available_staff"],
            "total_deployed_staff": plan["total_deployed_staff"],
            "total_recommended_staff": plan["total_recommended_staff"],
            "additional_staff_required": plan["additional_staff_required"],
            "standby_reserve": plan["standby_reserve"],
        },
    })


@staff_bp.route("/api/staff/recommendations", methods=["GET"])
def get_recommendations():
    return jsonify(StaffOptimizer.compute_recommendations())


@staff_bp.route("/api/staff/apply-recommendations", methods=["POST"])
def apply_recommendations():
    result = StaffOptimizer.apply_recommendations()
    AlertEngine.create_alert(
        title="Staff Allocation Plan Applied",
        description=f"Updated staff deployment across {result['applied_count']} mall zones.",
        zone_name="Mall Wide",
        priority="LOW",
        category="Staff",
        cooldown_minutes=0,
    )
    return jsonify(result)
