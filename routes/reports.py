from flask import Blueprint, Response, jsonify, request
from services.report_service import ReportService
from services.alert_engine import AlertEngine

reports_bp = Blueprint("reports", __name__)


@reports_bp.route("/api/reports", methods=["GET"])
def get_report():
    report_type = request.args.get("type", "daily_footfall")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    data = ReportService.build_report(report_type, start_date, end_date)
    return jsonify(data)


@reports_bp.route("/api/reports/export/csv", methods=["GET"])
def export_csv():
    report_type = request.args.get("type", "daily_footfall")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    data = ReportService.build_report(report_type, start_date, end_date)
    csv_text = ReportService.to_csv(data)

    AlertEngine.create_alert(
        title="Report Exported (CSV)",
        description=f"Generated CSV export for {data['title']}.",
        zone_name="Mall Wide",
        priority="LOW",
        category="System",
        cooldown_minutes=1,
    )

    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename=smartmall_{report_type}.csv"},
    )


@reports_bp.route("/api/reports/export/pdf", methods=["GET"])
def export_pdf():
    report_type = request.args.get("type", "daily_footfall")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    data = ReportService.build_report(report_type, start_date, end_date)
    pdf_bytes = ReportService.to_pdf_bytes(data)

    AlertEngine.create_alert(
        title="Report Exported (PDF)",
        description=f"Generated PDF export for {data['title']}.",
        zone_name="Mall Wide",
        priority="LOW",
        category="System",
        cooldown_minutes=1,
    )

    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=smartmall_{report_type}.pdf"},
    )
