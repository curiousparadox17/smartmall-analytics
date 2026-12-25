const analyticsCharts = {};

function renderOrReplaceChart(id, config) {
  const ctx = document.getElementById(id);
  if (!ctx) return;
  if (analyticsCharts[id]) analyticsCharts[id].destroy();
  analyticsCharts[id] = new Chart(ctx, config);
}

async function loadAnalytics() {
  const start = document.getElementById("analyticsStart").value;
  const end = document.getElementById("analyticsEnd").value;
  const zoneId = document.getElementById("analyticsZone").value;

  const params = new URLSearchParams();
  if (start) params.set("start_date", start);
  if (end) params.set("end_date", end);
  if (zoneId) params.set("zone_id", zoneId);

  try {
    const data = await apiFetch(`/api/analytics?${params.toString()}`);

    // Populate zone dropdown once
    const zoneSel = document.getElementById("analyticsZone");
    if (zoneSel.options.length <= 1 && data.filters.zones) {
      data.filters.zones.forEach((z) => {
        const opt = document.createElement("option");
        opt.value = z.id;
        opt.textContent = z.name;
        zoneSel.appendChild(opt);
      });
      zoneSel.value = String(data.filters.zone_id);
    }
    if (!start) document.getElementById("analyticsStart").value = data.filters.start_date;
    if (!end) document.getElementById("analyticsEnd").value = data.filters.end_date;

    const ins = data.insights;
    document.getElementById("insightBusiestDay").textContent = ins.busiest_day;
    document.getElementById("insightPeakTime").textContent = ins.peak_entry_time;
    document.getElementById("insightMostCrowded").textContent = ins.most_crowded_zone;
    document.getElementById("insightLeastCrowded").textContent = ins.least_crowded_zone;
    document.getElementById("insightAvgFootfall").textContent = ins.avg_daily_footfall.toLocaleString();
    document.getElementById("insightAvgOccPct").textContent = `${ins.avg_occupancy_pct}%`;

    const c = data.charts;

    renderOrReplaceChart("chartHourly", {
      type: "bar",
      data: {
        labels: c.hourly_footfall.labels,
        datasets: [{ label: "Entries", data: c.hourly_footfall.entries, backgroundColor: "#2563eb", borderRadius: 6 }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartDaily", {
      type: "line",
      data: {
        labels: c.daily_footfall.labels,
        datasets: [{
          label: "Daily Entries",
          data: c.daily_footfall.entries,
          borderColor: "#06b6d4",
          backgroundColor: "rgba(6, 182, 212, 0.14)",
          fill: true,
          tension: 0.35,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartWeekly", {
      type: "bar",
      data: {
        labels: c.weekly_comparison.labels,
        datasets: [{ label: "Avg Daily Footfall", data: c.weekly_comparison.avg_footfall, backgroundColor: "#7c3aed", borderRadius: 6 }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartZoneDist", {
      type: "bar",
      data: {
        labels: c.zone_distribution.labels,
        datasets: [
          { label: "Current", data: c.zone_distribution.current, backgroundColor: "#2563eb", borderRadius: 5 },
          { label: "Period Avg", data: c.zone_distribution.average, backgroundColor: "#94a3b8", borderRadius: 5 },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartPeakHours", {
      type: "line",
      data: {
        labels: c.peak_hours.labels,
        datasets: [{
          label: "Avg Occupancy",
          data: c.peak_hours.avg_occupancy,
          borderColor: "#f97316",
          backgroundColor: "rgba(249, 115, 22, 0.15)",
          fill: true,
          tension: 0.35,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartEntryExit", {
      type: "bar",
      data: {
        labels: c.entry_vs_exit.labels,
        datasets: [
          { label: "Entries", data: c.entry_vs_exit.entries, backgroundColor: "#10b981", borderRadius: 4 },
          { label: "Exits", data: c.entry_vs_exit.exits, backgroundColor: "#ef4444", borderRadius: 4 },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    renderOrReplaceChart("chartOccTrend", {
      type: "line",
      data: {
        labels: c.occupancy_trend.labels,
        datasets: [{
          label: "Avg Occupancy %",
          data: c.occupancy_trend.avg_pct,
          borderColor: "#7c3aed",
          backgroundColor: "rgba(124, 58, 237, 0.12)",
          fill: true,
          tension: 0.35,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, max: 100 } } },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("applyAnalyticsFilterBtn").addEventListener("click", loadAnalytics);
  loadAnalytics();
});
