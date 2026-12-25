let currentAlertPage = 1;

async function loadAlerts(page = currentAlertPage) {
  currentAlertPage = page;
  const priority = document.getElementById("alertPriorityFilter").value;
  const zone = document.getElementById("alertZoneFilter").value;
  const status = document.getElementById("alertStatusFilter").value;

  const params = new URLSearchParams({ priority, zone, status, page: String(page), per_page: "20" });
  try {
    const data = await apiFetch(`/api/alerts?${params.toString()}`);

    const zoneSel = document.getElementById("alertZoneFilter");
    if (zoneSel.options.length <= 1 && data.zones) {
      data.zones.forEach((z) => {
        const opt = document.createElement("option");
        opt.value = z;
        opt.textContent = z;
        zoneSel.appendChild(opt);
      });
    }

    document.getElementById("alertsSummaryBadge").textContent = `${data.unread_count} Unread / ${data.active_high_count} Active High`;

    const container = document.getElementById("alertsListContainer");
    const pager = document.getElementById("alertsPagination");

    if (!data.alerts.length) {
      container.innerHTML = `<p style="color:var(--text-muted);text-align:center;padding:24px;">No alerts match the current filter.</p>`;
      if (pager) pager.innerHTML = "";
      return;
    }

    container.innerHTML = data.alerts
      .map(
        (a) => `
        <div class="alert-row ${a.is_read ? "" : "unread"}">
          <div>
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
              <span class="badge ${a.priority === "HIGH" ? "badge-critical" : a.priority === "MEDIUM" ? "badge-high" : "badge-info"}">${a.priority}</span>
              <strong>${a.title}</strong>
              <span class="badge badge-purple">${a.zone_name}</span>
              ${a.is_resolved ? `<span class="badge badge-low">Resolved</span>` : ""}
              ${!a.is_read ? `<span class="badge badge-info">Unread</span>` : ""}
            </div>
            <div style="font-size:0.86rem;color:var(--text-secondary);">${a.description}</div>
            <div style="font-size:0.75rem;color:var(--text-muted);margin-top:5px;">
              ${new Date(a.created_at).toLocaleString()} &middot; Category: ${a.category}
            </div>
          </div>
          <div class="btn-group">
            ${!a.is_read ? `<button class="btn btn-sm btn-outline" onclick="markAlertRead(${a.id})">Mark Read</button>` : ""}
            ${!a.is_resolved ? `<button class="btn btn-sm btn-success" onclick="resolveAlert(${a.id})">Resolve</button>` : ""}
          </div>
        </div>`
      )
      .join("");

    if (pager) {
      const totalPages = data.pages || 1;
      pager.innerHTML = `
        <span class="pagination-info">Showing page ${data.page} of ${totalPages} (${data.total} alerts)</span>
        <div class="btn-group">
          <button class="btn btn-sm btn-outline" ${data.page <= 1 ? "disabled" : ""} onclick="loadAlerts(${data.page - 1})">Previous</button>
          <button class="btn btn-sm btn-outline" ${data.page >= totalPages ? "disabled" : ""} onclick="loadAlerts(${data.page + 1})">Next</button>
        </div>
      `;
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function markAlertRead(id) {
  await apiFetch(`/api/alerts/${id}/read`, { method: "PUT" });
  await loadAlerts(currentAlertPage);
  syncSystemStatus();
}

async function resolveAlert(id) {
  await apiFetch(`/api/alerts/${id}/resolve`, { method: "PUT" });
  showToast("Alert marked as resolved.", "success");
  await loadAlerts(currentAlertPage);
  syncSystemStatus();
}

document.addEventListener("DOMContentLoaded", () => {
  ["alertPriorityFilter", "alertZoneFilter", "alertStatusFilter"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => loadAlerts(1));
  });

  document.getElementById("markAllReadBtn").addEventListener("click", async () => {
    await apiFetch("/api/alerts/mark-all-read", { method: "PUT" });
    showToast("All alerts marked as read.", "success");
    await loadAlerts(1);
    syncSystemStatus();
  });

  document.getElementById("clearResolvedBtn").addEventListener("click", async () => {
    const res = await apiFetch("/api/alerts/clear-resolved", { method: "DELETE" });
    showToast(`Cleared ${res.deleted} resolved alert(s).`, "info");
    await loadAlerts(1);
    syncSystemStatus();
  });

  document.getElementById("evaluateAlertsBtn").addEventListener("click", async () => {
    const res = await apiFetch("/api/alerts/evaluate", { method: "POST" });
    showToast(`Threshold check complete (${res.new_alerts} new alert(s)).`, "success");
    await loadAlerts(1);
    syncSystemStatus();
  });

  loadAlerts(1);
});
