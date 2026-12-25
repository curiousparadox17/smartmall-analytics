from flask import Blueprint, Response, render_template
from database.seed import get_setting

pages_bp = Blueprint("pages", __name__)


@pages_bp.route("/favicon.ico")
def favicon():
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="14" fill="#2563eb"/>'
        '<text x="50%" y="54%" dominant-baseline="middle" text-anchor="middle" '
        'fill="#fff" font-family="Arial,sans-serif" font-size="30" font-weight="bold">SM</text></svg>'
    )
    return Response(svg, mimetype="image/svg+xml")


def _common_ctx(active_page, page_title):
    return {
        "active_page": active_page,
        "page_title": page_title,
        "mall_name": get_setting("mall_name", "SmartMall Analytics"),
        "operation_mode": get_setting("operation_mode", "DEMO"),
    }


@pages_bp.route("/")
@pages_bp.route("/dashboard")
def dashboard():
    return render_template("dashboard.html", **_common_ctx("dashboard", "Mall Command Dashboard"))


@pages_bp.route("/monitoring")
def monitoring():
    return render_template("monitoring.html", **_common_ctx("monitoring", "Live Crowd Monitoring"))


@pages_bp.route("/zones")
def zones():
    return render_template("zones.html", **_common_ctx("zones", "Mall Zone Management"))


@pages_bp.route("/analytics")
def analytics():
    return render_template("analytics.html", **_common_ctx("analytics", "Crowd Analytics"))


@pages_bp.route("/predictions")
def predictions():
    return render_template("predictions.html", **_common_ctx("predictions", "AI Crowd Prediction"))


@pages_bp.route("/queues")
def queues():
    return render_template("queues.html", **_common_ctx("queues", "Queue Monitoring & Wait Time"))


@pages_bp.route("/staff")
def staff():
    return render_template("staff.html", **_common_ctx("staff", "Staff Optimization"))


@pages_bp.route("/alerts")
def alerts():
    return render_template("alerts.html", **_common_ctx("alerts", "Alerts & Notifications"))


@pages_bp.route("/reports")
def reports():
    return render_template("reports.html", **_common_ctx("reports", "Reports & Exports"))


@pages_bp.route("/settings")
def settings():
    return render_template("settings.html", **_common_ctx("settings", "System Settings"))
