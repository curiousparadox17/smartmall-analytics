let liveCrowdChart = null;
let currentRange = "today";

function formatDelta(el, val) {
  if (!el) return;
  const num = Number(val || 0);
  el.textContent = `${num > 0 ? "+" : ""}${num}% vs prev`;
  el.className = `delta-pill ${num > 0 ? "delta-up" : num < 0 ? "delta-down" : "delta-neutral"}`;
}

function renderFootfallChart(chartData) {
  const ctx = document.getElementById("liveCrowdChart");
  if (!ctx) return;

  if (liveCrowdChart) {
    liveCrowdChart.destroy();
  }

  liveCrowdChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: chartData.labels,
      datasets: [
        {
          label: "Mall Occupancy",
          data: chartData.occupancy,
          borderColor: "#2563eb",
          backgroundColor: "rgba(37, 99, 235, 0.12)",
          fill: true,
          tension: 0.35,
          borderWidth: 2.5,
        },
        {
          label: "Entries",
          data: chartData.entries,
          borderColor: "#06b6d4",
          backgroundColor: "transparent",
          tension: 0.35,
          borderDash: [5, 4],
          borderWidth: 2,
        },
        {
          label: "Exits",
          data: chartData.exits,
          borderColor: "#7c3aed",
          backgroundColor: "transparent",
          tension: 0.35,
          borderWidth: 2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "top" } },
      scales: {
        y: { beginAtZero: true, grid: { color: "#f1f5f9" } },
        x: { grid: { display: false } },
      },
    },
  });
}

function renderZoneList(zones) {
  const container = document.getElementById("zoneDistributionList");
  if (!container) return;
  container.innerHTML = zones
    .map(
      (z) => `
      <div class="zone-bar-item">
        <div class="zone-bar-head">
          <div>
            <strong>${z.name}</strong>
            <span style="color:var(--text-muted);font-size:0.78rem;">(${z.current_occupancy}/${z.max_capacity})</span>
          </div>
          <div style="display:flex;align-items:center;gap:8px;">
            <span style="font-weight:700;">${z.occupancy_pct}%</span>
            <span class="badge ${statusBadgeClass(z.status)}">${z.status}</span>
          </div>
        </div>
        <div class="progress-track">
          <div class="progress-fill ${progressFillClass(z.status)}" style="width:${Math.min(100, z.occupancy_pct)}%"></div>
        </div>
      </div>`
    )
    .join("");
}

function renderFloorplan(zones) {
  const grid = document.getElementById("floorplanGrid");
  const inspector = document.getElementById("floorplanInspector");
  if (!grid) return;

  grid.innerHTML = "";
  zones.forEach((z) => {
    const cls = `fp-${z.status.toLowerCase()}`;
    const tile = document.createElement("div");
    tile.className = `floorplan-tile ${cls}`;
    tile.innerHTML = `
      <div class="fp-floor">${z.floor_label} &middot; ${z.zone_code}</div>
      <div class="fp-title">${z.name}</div>
      <div class="fp-count">${z.current_occupancy} <span style="font-size:0.78rem;font-weight:500;">/ ${z.max_capacity}</span></div>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:6px;font-size:0.76rem;font-weight:700;">
        <span>${z.occupancy_pct}%</span>
        <span>${z.status}</span>
      </div>
    `;
    const inspectFn = () => {
      if (!inspector) return;
      inspector.innerHTML = `
        <strong>${z.name} (${z.floor_label})</strong> &mdash;
        Occupancy: <strong>${z.current_occupancy} / ${z.max_capacity} (${z.occupancy_pct}%)</strong> |
        Status: <span class="badge ${statusBadgeClass(z.status)}">${z.status}</span> |
        Assigned Staff: <strong>${z.assigned_staff}</strong>
      `;
    };
    tile.addEventListener("mouseenter", inspectFn);
    tile.addEventListener("click", inspectFn);
    grid.appendChild(tile);
  });
}

function renderRecentAlerts(alerts) {
  const container = document.getElementById("recentAlertsList");
  if (!container) return;
  if (!alerts.length) {
    container.innerHTML = `<p style="color:var(--text-muted);font-size:0.86rem;">No recent alerts.</p>`;
    return;
  }
  container.innerHTML = alerts
    .map(
      (a) => `
      <div class="alert-row ${a.is_read ? "" : "unread"}">
        <div>
          <div style="display:flex;align-items:center;gap:8px;margin-bottom:3px;">
            <span class="badge ${a.priority === "HIGH" ? "badge-critical" : a.priority === "MEDIUM" ? "badge-high" : "badge-info"}">${a.priority}</span>
            <strong style="font-size:0.86rem;">${a.title}</strong>
          </div>
          <div style="font-size:0.8rem;color:var(--text-secondary);">${a.description}</div>
          <div style="font-size:0.73rem;color:var(--text-muted);margin-top:4px;">${a.zone_name} &middot; ${new Date(a.created_at).toLocaleTimeString()}</div>
        </div>
      </div>`
    )
    .join("");
}

function renderStaffSummary(staff) {
  document.getElementById("staffAvailable").textContent = staff.total_available;
  document.getElementById("staffDeployed").textContent = staff.currently_deployed;
  document.getElementById("staffRequired").textContent = staff.staff_required;
  document.getElementById("staffShortage").textContent = staff.staff_shortage;

  const tbody = document.getElementById("staffSummaryTable");
  if (!tbody) return;
  const rows = staff.top_recommendations || [];
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="5" style="text-align:center;color:var(--text-muted);">All mall zones have optimal staffing coverage.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td><strong>${r.zone_name}</strong></td>
        <td>${r.current_occupancy} / ${r.max_capacity} (${r.occupancy_pct}%)</td>
        <td>${r.current_staff}</td>
        <td><strong>${r.recommended_staff}</strong></td>
        <td><span class="badge ${r.delta > 0 ? "badge-high" : "badge-low"}">${r.action}</span></td>
      </tr>`
    )
    .join("");
}

async function loadDashboard() {
  try {
    const data = await apiFetch(`/api/dashboard?range=${currentRange}`);
    const k = data.kpis;
    document.getElementById("kpiCustomers").textContent = k.total_customers_inside.toLocaleString();
    document.getElementById("kpiOccPct").textContent = `${k.overall_occupancy_pct}% total mall capacity`;
    formatDelta(document.getElementById("kpiCustomersDelta"), k.customers_change_pct);

    document.getElementById("kpiEntries").textContent = k.total_entries_today.toLocaleString();
    formatDelta(document.getElementById("kpiEntriesDelta"), k.entries_change_pct);

    document.getElementById("kpiExits").textContent = k.total_exits_today.toLocaleString();
    formatDelta(document.getElementById("kpiExitsDelta"), k.exits_change_pct);

    document.getElementById("kpiCrowded").textContent = `${k.crowded_zones_count} / ${k.total_zones_count}`;

    const banner = document.getElementById("dashboardModeBanner");
    const bannerText = document.getElementById("dashboardModeText");
    if (data.operation_mode === "DEMO") {
      banner.className = "info-banner warn";
      bannerText.innerHTML = "<strong>DEMO MODE ACTIVE:</strong> Dashboard metrics are powered by controlled simulated crowd &amp; entry/exit telemetry. Switch to Live Camera Mode or open Live Monitoring for OpenCV video processing.";
    } else {
      banner.className = "info-banner";
      bannerText.innerHTML = "<strong>LIVE CAMERA MODE ACTIVE:</strong> Telemetry reflects live database &amp; active computer vision feeds.";
    }

    if (typeof applySystemStatusToTopbar === "function") {
      applySystemStatusToTopbar(data);
    }

    renderFootfallChart(data.footfall_chart);
    renderZoneList(data.zones);
    renderFloorplan(data.zones);
    renderRecentAlerts(data.recent_alerts);
    renderStaffSummary(data.staff_summary);
    await loadHardwarePanel();
  } catch (err) {
    showToast(`Dashboard error: ${err.message}`, "error");
  }
}

function renderHardwareStatus(st) {
  const d = st.device || {};
  const isSim = Boolean(st.is_simulated);
  const hwConn = Boolean(st.hardware_connected);

  const srcBadge = document.getElementById("hwSourceBadge");
  if (srcBadge) {
    srcBadge.textContent = isSim ? "SIMULATED" : "LIVE HARDWARE";
    srcBadge.className = `badge ${isSim ? "badge-moderate" : "badge-low"}`;
  }

  const banner = document.getElementById("hwModeBanner");
  const bannerText = document.getElementById("hwModeBannerText");
  if (banner && bannerText) {
    if (hwConn) {
      banner.className = "info-banner";
      bannerText.innerHTML = `<strong>LIVE ESP32 CONNECTED:</strong> Receiving real-time HC-SR04 ultrasonic readings from <code>${d.device_id}</code>.`;
    } else if (isSim) {
      banner.className = "info-banner warn";
      bannerText.innerHTML = `<strong>SIMULATION MODE (SIMULATED DATA):</strong> Physical ESP32 is not connected. Readings are labeled <strong>SIMULATED</strong> and will switch automatically when a real ESP32 posts to <code>http://${st.server_ipv4}:5000/api/hardware/sensor-data</code>.`;
    } else {
      banner.className = "info-banner warn";
      bannerText.innerHTML = `<strong>ESP32 OFFLINE:</strong> Waiting for physical ESP32 heartbeat at <code>http://${st.server_ipv4}:5000/api/hardware/sensor-data</code>.`;
    }
  }

  document.getElementById("hwCommStatus").textContent = st.communication_status || "--";
  document.getElementById("hwDeviceId").textContent = d.device_id || "ESP32-GATE-01";
  document.getElementById("hwEndpointHint").textContent = `LAN API: http://${st.server_ipv4 || "127.0.0.1"}:5000/api/hardware/sensor-data`;

  const connEl = document.getElementById("hwConnStatus");
  connEl.textContent = d.device_status || "Offline";
  connEl.className = `badge ${d.device_status === "Online" ? "badge-low" : d.device_status === "Simulated" ? "badge-moderate" : "badge-critical"}`;

  document.getElementById("hwDistance").textContent =
    d.last_distance_cm !== null && d.last_distance_cm !== undefined ? `${d.last_distance_cm} cm` : "-- cm";
  document.getElementById("hwPresence").textContent =
    d.last_distance_cm === null || d.last_distance_cm === undefined
      ? "Waiting..."
      : d.presence_detected
      ? "Object Detected"
      : "Clear";

  document.getElementById("hwEventsCount").textContent = d.entrance_events_count ?? 0;
  document.getElementById("hwLastTimestamp").textContent = d.last_seen_at
    ? new Date(d.last_seen_at).toLocaleTimeString()
    : "No readings yet";

  const isRed = d.led_state === "RED";
  const ledDot = document.getElementById("hwLedDot");
  const ledLabel = document.getElementById("hwLedLabel");
  if (ledDot && ledLabel) {
    ledDot.className = `hw-led-dot ${isRed ? "red" : "green"}`;
    ledLabel.textContent = isRed ? "RED (High Occupancy)" : "GREEN (Normal Occupancy)";
    ledLabel.style.color = isRed ? "var(--red)" : "var(--green)";
  }

  document.getElementById("hwThresholdText").textContent = st.occupancy_threshold;
  const threshInput = document.getElementById("hwThresholdInput");
  const rangeInput = document.getElementById("hwRangeInput");
  if (threshInput && document.activeElement !== threshInput) threshInput.value = st.occupancy_threshold;
  if (rangeInput && document.activeElement !== rangeInput) rangeInput.value = st.detection_range_cm;

  const simTickBtn = document.getElementById("hwSimTickBtn");
  if (simTickBtn) {
    simTickBtn.disabled = hwConn || !st.simulation_mode;
  }
}

function renderHardwareHistory(hist) {
  const tbody = document.getElementById("hwHistoryTable");
  if (!tbody) return;
  const rows = hist.readings || [];
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);">No sensor readings recorded yet. Click "Simulate Sensor Reading" or connect ESP32.</td></tr>`;
    return;
  }
  tbody.innerHTML = rows
    .map(
      (r) => `
      <tr>
        <td>${new Date(r.recorded_at).toLocaleTimeString()}</td>
        <td><code>${r.device_id}</code></td>
        <td><strong>${r.distance_cm} cm</strong></td>
        <td><span class="badge ${r.presence_detected ? "badge-high" : "badge-low"}">${r.presence_detected ? "Detected" : "Clear"}</span></td>
        <td>${r.counted_event ? '<span class="badge badge-info">+1 Entry</span>' : '<span style="color:var(--text-muted);font-size:0.78rem;">--</span>'}</td>
        <td><span class="badge ${r.led_state === "RED" ? "badge-critical" : "badge-low"}">${r.led_state}</span></td>
        <td><span class="badge ${r.source_mode === "HARDWARE" ? "badge-low" : "badge-moderate"}">${r.source_mode}</span></td>
      </tr>`
    )
    .join("");
}

async function loadHardwarePanel() {
  try {
    const [st, hist] = await Promise.all([
      apiFetch("/api/hardware/status"),
      apiFetch("/api/hardware/history?limit=10"),
    ]);
    renderHardwareStatus(st);
    renderHardwareHistory(hist);
  } catch (err) {
    // non-fatal if hardware route unavailable
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("#rangeTabs .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#rangeTabs .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentRange = btn.dataset.range;
      loadDashboard();
    });
  });

  const hwForm = document.getElementById("hwThresholdForm");
  if (hwForm) {
    hwForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await apiFetch("/api/hardware/config", {
          method: "POST",
          body: JSON.stringify({
            occupancy_threshold: Number(document.getElementById("hwThresholdInput").value),
            detection_range_cm: Number(document.getElementById("hwRangeInput").value),
          }),
        });
        renderHardwareStatus(res);
        showToast(`Hardware threshold updated to ${res.occupancy_threshold}.`, "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  const hwSimBtn = document.getElementById("hwSimTickBtn");
  if (hwSimBtn) {
    hwSimBtn.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/hardware/simulate-tick", { method: "POST" });
        if (res.skipped) {
          showToast(res.reason, "info");
        } else {
          showToast(
            `Simulated HC-SR04: ${res.reading.distance_cm} cm (${res.counted_event ? "+1 Entry" : "No new entry"})`,
            "success"
          );
        }
        await loadDashboard();
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  const hwToggleBtn = document.getElementById("hwToggleSimBtn");
  if (hwToggleBtn) {
    hwToggleBtn.addEventListener("click", async () => {
      try {
        const current = await apiFetch("/api/hardware/status");
        const next = !current.simulation_mode;
        const res = await apiFetch("/api/hardware/simulation-mode", {
          method: "POST",
          body: JSON.stringify({ enabled: next }),
        });
        renderHardwareStatus(res);
        showToast(`Hardware simulation mode ${next ? "enabled" : "disabled"}.`, "info");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  const hwResetBtn = document.getElementById("hwResetCountBtn");
  if (hwResetBtn) {
    hwResetBtn.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/hardware/reset-counter", { method: "POST" });
        renderHardwareStatus(res);
        showToast("Hardware entrance counter reset to 0.", "success");
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  loadDashboard();
  window.addEventListener("smartmall:refresh", loadDashboard);
  setInterval(() => {
    if (!document.hidden) loadHardwarePanel();
  }, 4000);
  setInterval(() => {
    if (!document.hidden) loadDashboard();
  }, 20000);
});
