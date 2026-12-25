from collections import defaultdict
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request

from database.db import db
from database.models import CrowdRecord, EntryExitRecord, MallZone

analytics_bp = Blueprint("analytics", __name__)


@analytics_bp.route("/api/analytics", methods=["GET"])
def get_analytics():
    zone_id = request.args.get("zone_id", default="all")
    start_str = request.args.get("start_date")
    end_str = request.args.get("end_date")

    now = datetime.now()
    try:
        end_dt = datetime.strptime(end_str, "%Y-%m-%d").replace(hour=23, minute=59, second=59) if end_str else now
    except ValueError:
        end_dt = now

    try:
        start_dt = datetime.strptime(start_str, "%Y-%m-%d") if start_str else (end_dt - timedelta(days=14))
    except ValueError:
        start_dt = end_dt - timedelta(days=14)

    cr_q = db.session.query(
        CrowdRecord.zone_id,
        CrowdRecord.occupancy_count,
        CrowdRecord.occupancy_pct,
        CrowdRecord.recorded_at,
    ).filter(
        CrowdRecord.recorded_at >= start_dt,
        CrowdRecord.recorded_at <= end_dt,
    )
    ee_q = db.session.query(
        EntryExitRecord.entries,
        EntryExitRecord.exits,
        EntryExitRecord.recorded_at,
    ).filter(
        EntryExitRecord.recorded_at >= start_dt,
        EntryExitRecord.recorded_at <= end_dt,
    )

    selected_zone = None
    if zone_id != "all":
        try:
            zid = int(zone_id)
            cr_q = cr_q.filter(CrowdRecord.zone_id == zid)
            ee_q = ee_q.filter(EntryExitRecord.zone_id == zid)
            selected_zone = zid
        except ValueError:
            pass

    crowd_rows = cr_q.order_by(CrowdRecord.recorded_at.asc()).all()
    ee_rows = ee_q.order_by(EntryExitRecord.recorded_at.asc()).all()
    zones = MallZone.query.order_by(MallZone.id).all()

    # 1. Hourly customer footfall & 5. Peak-hour analysis
    hourly_entries = defaultdict(int)
    hourly_exits = defaultdict(int)
    hourly_occ_sum = defaultdict(int)
    hourly_occ_cnt = defaultdict(int)

    for entries, exits, recorded_at in ee_rows:
        hr = recorded_at.hour
        hourly_entries[hr] += entries
        hourly_exits[hr] += exits

    for _zid, occupancy_count, _occ_pct, recorded_at in crowd_rows:
        hr = recorded_at.hour
        hourly_occ_sum[hr] += occupancy_count
        hourly_occ_cnt[hr] += 1

    hours = list(range(9, 23))
    hour_labels = [f"{h:02d}:00" for h in hours]
    hourly_footfall = [hourly_entries[h] for h in hours]
    hourly_avg_occ = [
        round(hourly_occ_sum[h] / max(1, hourly_occ_cnt[h]), 1) for h in hours
    ]

    # 2. Daily footfall & 6. Entry vs Exit comparison & 7. Avg occupancy trend
    daily_ee = defaultdict(lambda: {"entries": 0, "exits": 0})
    daily_occ = defaultdict(lambda: {"sum": 0, "cnt": 0, "pct_sum": 0.0})
    for entries, exits, recorded_at in ee_rows:
        d = recorded_at.strftime("%Y-%m-%d")
        daily_ee[d]["entries"] += entries
        daily_ee[d]["exits"] += exits
    for _zid, occupancy_count, occupancy_pct, recorded_at in crowd_rows:
        d = recorded_at.strftime("%Y-%m-%d")
        daily_occ[d]["sum"] += occupancy_count
        daily_occ[d]["pct_sum"] += occupancy_pct
        daily_occ[d]["cnt"] += 1

    sorted_days = sorted(set(list(daily_ee.keys()) + list(daily_occ.keys())))[-14:]
    daily_labels = sorted_days
    daily_entries = [daily_ee[d]["entries"] for d in sorted_days]
    daily_exits = [daily_ee[d]["exits"] for d in sorted_days]
    daily_avg_occ = [
        round(daily_occ[d]["sum"] / max(1, daily_occ[d]["cnt"]), 1) for d in sorted_days
    ]
    daily_avg_pct = [
        round(daily_occ[d]["pct_sum"] / max(1, daily_occ[d]["cnt"]), 1) for d in sorted_days
    ]

    # 3. Weekly crowd comparison (Mon - Sun)
    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    weekday_entries = defaultdict(int)
    weekday_days = defaultdict(set)
    for entries, _exits, recorded_at in ee_rows:
        wd = recorded_at.weekday()
        weekday_entries[wd] += entries
        weekday_days[wd].add(recorded_at.date())

    weekly_avg_footfall = [
        round(weekday_entries[i] / max(1, len(weekday_days[i])), 1) for i in range(7)
    ]

    # 4. Zone-wise customer distribution
    zone_occ_sum = defaultdict(int)
    zone_occ_cnt = defaultdict(int)
    for r_zid, occupancy_count, _occ_pct, _recorded_at in crowd_rows:
        zone_occ_sum[r_zid] += occupancy_count
        zone_occ_cnt[r_zid] += 1

    zone_labels = [z.name for z in zones]
    zone_current_vals = [z.current_occupancy for z in zones]
    zone_avg_vals = [
        round(zone_occ_sum[z.id] / max(1, zone_occ_cnt[z.id]), 1) if zone_occ_cnt[z.id] else z.current_occupancy
        for z in zones
    ]

    # Analytical insights
    busiest_wd_idx = max(range(7), key=lambda i: weekly_avg_footfall[i])
    peak_hr = max(hours, key=lambda h: hourly_entries[h])
    most_crowded = max(zones, key=lambda z: z.occupancy_pct, default=None)
    least_crowded = min(zones, key=lambda z: z.occupancy_pct, default=None)
    avg_daily_footfall = round(sum(daily_entries) / max(1, len(daily_entries)), 1)
    avg_occ_pct = round(sum(daily_avg_pct) / max(1, len(daily_avg_pct)), 1)

    return jsonify({
        "filters": {
            "start_date": start_dt.strftime("%Y-%m-%d"),
            "end_date": end_dt.strftime("%Y-%m-%d"),
            "zone_id": selected_zone or "all",
            "zones": [{"id": z.id, "name": z.name} for z in zones],
        },
        "insights": {
            "busiest_day": weekday_names[busiest_wd_idx],
            "peak_entry_time": f"{peak_hr:02d}:00 - {(peak_hr + 1) % 24:02d}:00",
            "most_crowded_zone": f"{most_crowded.name} ({most_crowded.occupancy_pct}%)" if most_crowded else "N/A",
            "least_crowded_zone": f"{least_crowded.name} ({least_crowded.occupancy_pct}%)" if least_crowded else "N/A",
            "avg_daily_footfall": avg_daily_footfall,
            "avg_occupancy_pct": avg_occ_pct,
        },
        "charts": {
            "hourly_footfall": {"labels": hour_labels, "entries": hourly_footfall, "avg_occupancy": hourly_avg_occ},
            "daily_footfall": {"labels": daily_labels, "entries": daily_entries, "exits": daily_exits},
            "weekly_comparison": {"labels": weekday_names, "avg_footfall": weekly_avg_footfall},
            "zone_distribution": {"labels": zone_labels, "current": zone_current_vals, "average": zone_avg_vals},
            "peak_hours": {"labels": hour_labels, "avg_occupancy": hourly_avg_occ},
            "entry_vs_exit": {"labels": daily_labels, "entries": daily_entries, "exits": daily_exits},
            "occupancy_trend": {"labels": daily_labels, "avg_occupancy": daily_avg_occ, "avg_pct": daily_avg_pct},
        },
    })
