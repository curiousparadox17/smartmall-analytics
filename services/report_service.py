import csv
import io
from collections import defaultdict
from datetime import datetime, timedelta

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from database.models import CrowdRecord, EntryExitRecord, MallZone, QueueRecord
from database.seed import get_setting, get_thresholds
from ai.staff_optimizer import StaffOptimizer


class ReportService:
    """Generates structured reports from database telemetry with CSV and PDF export."""

    REPORT_TYPES = {
        "daily_footfall": "Daily Footfall Report",
        "weekly_footfall": "Weekly Footfall Report",
        "monthly_footfall": "Monthly Footfall Report",
        "zone_distribution": "Zone-wise Crowd Distribution Report",
        "queue_wait": "Queue Waiting Times Report",
        "staff_allocation": "Staff Allocation & Optimization Report",
    }

    @classmethod
    def build_report(cls, report_type="daily_footfall", start_date=None, end_date=None):
        if report_type not in cls.REPORT_TYPES:
            report_type = "daily_footfall"

        now = datetime.now()
        if end_date:
            try:
                end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            except ValueError:
                end_dt = now
        else:
            end_dt = now

        default_days = 1 if report_type == "daily_footfall" else (7 if report_type == "weekly_footfall" else 30)
        if start_date:
            try:
                start_dt = datetime.strptime(start_date, "%Y-%m-%d").replace(hour=0, minute=0, second=0)
            except ValueError:
                start_dt = end_dt - timedelta(days=default_days)
        else:
            start_dt = (end_dt - timedelta(days=default_days)).replace(hour=0, minute=0, second=0)

        thresholds = get_thresholds()
        mall_name = get_setting("mall_name", "SmartMall Analytics")
        mode = get_setting("operation_mode", "DEMO")

        columns = []
        rows = []
        chart_labels = []
        chart_values = []
        summary = {}

        if report_type in ("daily_footfall", "weekly_footfall", "monthly_footfall"):
            ee_rows = (
                EntryExitRecord.query.filter(
                    EntryExitRecord.recorded_at >= start_dt,
                    EntryExitRecord.recorded_at <= end_dt,
                )
                .order_by(EntryExitRecord.recorded_at.asc())
                .all()
            )
            cr_rows = (
                CrowdRecord.query.filter(
                    CrowdRecord.recorded_at >= start_dt,
                    CrowdRecord.recorded_at <= end_dt,
                )
                .order_by(CrowdRecord.recorded_at.asc())
                .all()
            )

            bucket_fmt = "%Y-%m-%d %H:00" if report_type == "daily_footfall" else "%Y-%m-%d"
            agg = defaultdict(lambda: {"entries": 0, "exits": 0, "occ_sum": 0, "occ_n": 0})
            for r in ee_rows:
                key = r.recorded_at.strftime(bucket_fmt)
                agg[key]["entries"] += r.entries
                agg[key]["exits"] += r.exits
            for r in cr_rows:
                key = r.recorded_at.strftime(bucket_fmt)
                agg[key]["occ_sum"] += r.occupancy_count
                agg[key]["occ_n"] += 1

            columns = ["Period", "Total Entries", "Total Exits", "Net Flow", "Avg Occupancy"]
            total_in = 0
            total_out = 0
            for period in sorted(agg.keys()):
                d = agg[period]
                avg_occ = round(d["occ_sum"] / max(1, d["occ_n"]), 1)
                net = d["entries"] - d["exits"]
                rows.append([period, d["entries"], d["exits"], net, avg_occ])
                chart_labels.append(period)
                chart_values.append(d["entries"])
                total_in += d["entries"]
                total_out += d["exits"]

            summary = {
                "Total Entries": total_in,
                "Total Exits": total_out,
                "Net Mall Flow": total_in - total_out,
                "Periods Analyzed": len(rows),
            }

        elif report_type == "zone_distribution":
            zones = MallZone.query.order_by(MallZone.current_occupancy.desc()).all()
            columns = ["Zone Code", "Zone Name", "Floor", "Occupancy", "Max Capacity", "Density %", "Status", "Staff"]
            for z in zones:
                zd = z.to_dict(thresholds["moderate"], thresholds["high"], thresholds["critical"])
                rows.append([
                    zd["zone_code"], zd["name"], zd["floor_label"],
                    zd["current_occupancy"], zd["max_capacity"],
                    f"{zd['occupancy_pct']}%", zd["status"], zd["assigned_staff"],
                ])
                chart_labels.append(zd["name"])
                chart_values.append(zd["current_occupancy"])

            total_occ = sum(z.current_occupancy for z in zones)
            total_cap = sum(z.max_capacity for z in zones) or 1
            summary = {
                "Total Customers Inside": total_occ,
                "Total Mall Capacity": total_cap,
                "Overall Density": f"{round((total_occ / total_cap) * 100, 1)}%",
                "Zones Monitored": len(zones),
            }

        elif report_type == "queue_wait":
            queues = QueueRecord.query.order_by(QueueRecord.estimated_wait_min.desc()).all()
            columns = ["Queue Name", "Zone", "People Waiting", "Active Counters", "Avg Service (min)", "Est. Wait (min)", "Status", "Source"]
            for q in queues:
                qd = q.to_dict(wait_threshold=thresholds["queue_wait"])
                rows.append([
                    qd["queue_name"], qd["zone_name"], qd["people_in_queue"],
                    qd["active_counters"], qd["avg_service_time_min"],
                    qd["estimated_wait_min"], qd["status"], qd["data_source"],
                ])
                chart_labels.append(qd["queue_name"])
                chart_values.append(qd["estimated_wait_min"])

            summary = {
                "Total Queues Monitored": len(queues),
                "Total People Waiting": sum(q.people_in_queue for q in queues),
                "Avg Wait Time (min)": round(sum(q.estimated_wait_min for q in queues) / max(1, len(queues)), 1),
                "Wait Threshold (min)": thresholds["queue_wait"],
            }

        elif report_type == "staff_allocation":
            plan = StaffOptimizer.compute_recommendations()
            columns = ["Mall Zone", "Current Crowd", "Density %", "Current Staff", "Recommended Staff", "Delta", "Action"]
            for r in plan["recommendations"]:
                rows.append([
                    r["zone_name"], r["current_occupancy"], f"{r['occupancy_pct']}%",
                    r["current_staff"], r["recommended_staff"], r["delta"], r["action"],
                ])
                chart_labels.append(r["zone_name"])
                chart_values.append(r["recommended_staff"])

            summary = {
                "Total Available Staff": plan["total_available_staff"],
                "Deployed Staff": plan["total_deployed_staff"],
                "Recommended Staff": plan["total_recommended_staff"],
                "Additional Required": plan["additional_staff_required"],
            }

        return {
            "report_type": report_type,
            "title": cls.REPORT_TYPES[report_type],
            "mall_name": mall_name,
            "data_mode": "Simulated Demo Dataset" if mode == "DEMO" else "Live Camera & DB Telemetry",
            "generated_at": now.strftime("%Y-%m-%d %H:%M:%S"),
            "date_range": f"{start_dt.strftime('%Y-%m-%d')} to {end_dt.strftime('%Y-%m-%d')}",
            "summary": summary,
            "columns": columns,
            "rows": rows,
            "chart": {"labels": chart_labels, "values": chart_values},
        }

    @classmethod
    def to_csv(cls, report_data):
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([report_data["mall_name"], report_data["title"]])
        writer.writerow(["Generated At", report_data["generated_at"], "Data Mode", report_data["data_mode"]])
        writer.writerow(["Date Range", report_data["date_range"]])
        writer.writerow([])
        writer.writerow(report_data["columns"])
        for row in report_data["rows"]:
            writer.writerow(row)
        return buf.getvalue()

    @classmethod
    def to_pdf_bytes(cls, report_data):
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=letter, topMargin=36, bottomMargin=36)
        styles = getSampleStyleSheet()
        elements = []

        elements.append(Paragraph(f"{report_data['mall_name']} — {report_data['title']}", styles["Title"]))
        elements.append(
            Paragraph(
                f"Generated: {report_data['generated_at']} | Range: {report_data['date_range']} | Source: {report_data['data_mode']}",
                styles["Normal"],
            )
        )
        elements.append(Spacer(1, 12))

        # Summary block
        summary_items = [[k, str(v)] for k, v in report_data["summary"].items()]
        if summary_items:
            sum_table = Table([["Metric", "Value"]] + summary_items, colWidths=[220, 180])
            sum_table.setStyle(
                TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("PADDING", (0, 0), (-1, -1), 6),
                ])
            )
            elements.append(sum_table)
            elements.append(Spacer(1, 16))

        # Data table
        table_data = [report_data["columns"]] + [[str(cell) for cell in r] for r in report_data["rows"][:40]]
        data_table = Table(table_data, repeatRows=1)
        data_table.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("PADDING", (0, 0), (-1, -1), 5),
            ])
        )
        elements.append(data_table)

        doc.build(elements)
        buf.seek(0)
        return buf.getvalue()
