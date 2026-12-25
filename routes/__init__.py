from routes.pages import pages_bp
from routes.dashboard import dashboard_bp
from routes.zones import zones_bp
from routes.monitoring import monitoring_bp
from routes.analytics import analytics_bp
from routes.prediction import prediction_bp
from routes.queues import queues_bp
from routes.staff import staff_bp
from routes.alerts import alerts_bp
from routes.reports import reports_bp
from routes.settings import settings_bp
from routes.hardware import hardware_bp


def register_blueprints(app):
    for bp in (
        pages_bp,
        dashboard_bp,
        zones_bp,
        monitoring_bp,
        analytics_bp,
        prediction_bp,
        queues_bp,
        staff_bp,
        alerts_bp,
        reports_bp,
        settings_bp,
        hardware_bp,
    ):
        app.register_blueprint(bp)
