let staffChart = null;

function renderStaffPlan(plan) {
  document.getElementById("stfAvail").textContent = plan.total_available_staff;
  document.getElementById("stfDeployed").textContent = plan.total_deployed_staff;
  document.getElementById("stfStandby").textContent = plan.standby_reserve;
  document.getElementById("stfRecommended").textContent = plan.total_recommended_staff;
  document.getElementById("stfRatio").textContent = `1 : ${plan.staff_ratio} visitors`;
  document.getElementById("stfShortage").textContent = plan.additional_staff_required;
  document.getElementById("stfShortageZones").textContent =
    plan.shortage_zones.length ? `Shortage in: ${plan.shortage_zones.join(", ")}` : "No zone shortages";

  const tbody = document.getElementById("staffRecTableBody");
  tbody.innerHTML = plan.recommendations
    .map(
      (r) => `
      <tr>
        <td>
          <strong>${r.zone_name}</strong>
          <div style="font-size:0.74rem;color:var(--text-muted);">${r.reason}</div>
        </td>
        <td>${r.current_occupancy} / ${r.max_capacity} (${r.occupancy_pct}%)</td>
        <td>${r.predicted_30m}</td>
        <td>${r.current_staff}</td>
        <td><strong>${r.recommended_staff}</strong></td>
        <td>
          <span class="badge ${r.delta >= 2 ? "badge-critical" : r.delta > 0 ? "badge-high" : r.delta < 0 ? "badge-info" : "badge-low"}">
            ${r.action}
          </span>
        </td>
      </tr>`
    )
    .join("");

  const ctx = document.getElementById("staffDistChart");
  if (staffChart) staffChart.destroy();
  staffChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: plan.recommendations.map((r) => r.zone_name),
      datasets: [
        { label: "Current Staff", data: plan.recommendations.map((r) => r.current_staff), backgroundColor: "#94a3b8", borderRadius: 5 },
        { label: "Recommended Staff", data: plan.recommendations.map((r) => r.recommended_staff), backgroundColor: "#2563eb", borderRadius: 5 },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false },
  });
}

async function loadStaffData() {
  try {
    const [recData, staffData] = await Promise.all([
      apiFetch("/api/staff/recommendations"),
      apiFetch("/api/staff"),
    ]);
    renderStaffPlan(recData);

    const histBody = document.getElementById("staffHistoryBody");
    if (!staffData.allocation_history.length) {
      histBody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);">No saved allocation runs yet. Click "Apply & Save Plan" above.</td></tr>`;
    } else {
      histBody.innerHTML = staffData.allocation_history
        .map(
          (h) => `
          <tr>
            <td>${new Date(h.created_at).toLocaleString()}</td>
            <td><strong>${h.zone_name}</strong></td>
            <td>${h.previous_staff}</td>
            <td>${h.recommended_staff}</td>
            <td><strong>${h.applied_staff}</strong></td>
            <td><span class="badge badge-info">${h.action}</span></td>
            <td style="font-size:0.8rem;color:var(--text-secondary);">${h.reason}</td>
          </tr>`
        )
        .join("");
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("generateStaffPlanBtn").addEventListener("click", async () => {
    try {
      const plan = await apiFetch("/api/staff/recommendations");
      renderStaffPlan(plan);
      showToast("Generated updated staff allocation recommendations.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("applyStaffPlanBtn").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/staff/apply-recommendations", { method: "POST" });
      showToast(`Applied staff plan across ${res.applied_count} zones.`, "success");
      await loadStaffData();
      window.dispatchEvent(new CustomEvent("smartmall:refresh"));
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  loadStaffData();
  window.addEventListener("smartmall:refresh", loadStaffData);
});
