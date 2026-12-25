let predictionChart = null;

function renderPredictionData(data) {
  const banner = document.getElementById("predModelBanner");
  const bannerText = document.getElementById("predModelText");
  banner.className = data.is_trained_ml ? "info-banner" : "info-banner warn";
  bannerText.innerHTML = `<strong>Model Engine:</strong> ${data.model_used} &middot; Training Samples: <strong>${data.training_samples}</strong>${
    data.validation_mae !== null ? ` &middot; Validation MAE: <strong>${data.validation_mae} persons</strong>` : ""
  }`;

  const [c15, c30, c60] = data.horizon_cards;
  if (c15) {
    document.getElementById("pred15Count").textContent = `${c15.predicted_count} (${c15.predicted_pct}%)`;
    document.getElementById("pred15Time").textContent = `Target: ${c15.target_time}`;
    document.getElementById("pred15Risk").textContent = c15.risk_level;
    document.getElementById("pred15Risk").className = `badge ${statusBadgeClass(c15.risk_level)}`;
  }
  if (c30) {
    document.getElementById("pred30Count").textContent = `${c30.predicted_count} (${c30.predicted_pct}%)`;
    document.getElementById("pred30Time").textContent = `Target: ${c30.target_time}`;
    document.getElementById("pred30Risk").textContent = c30.risk_level;
    document.getElementById("pred30Risk").className = `badge ${statusBadgeClass(c30.risk_level)}`;
  }
  if (c60) {
    document.getElementById("pred60Count").textContent = `${c60.predicted_count} (${c60.predicted_pct}%)`;
    document.getElementById("pred60Time").textContent = `Target: ${c60.target_time}`;
    document.getElementById("pred60Risk").textContent = c60.risk_level;
    document.getElementById("pred60Risk").className = `badge ${statusBadgeClass(c60.risk_level)}`;
  }

  document.getElementById("predBusiestZone").textContent = `${data.busiest_zone} (${data.busiest_zone_pct}%)`;
  document.getElementById("predPrepTime").textContent = data.recommended_prep_time;
  document.getElementById("predOverallRisk").textContent = `${data.congestion_risk} Risk`;
  document.getElementById("predOverallRisk").className = `badge ${statusBadgeClass(data.congestion_risk)}`;

  const ctx = document.getElementById("predictionChart");
  if (predictionChart) predictionChart.destroy();
  predictionChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: data.chart.labels,
      datasets: [
        {
          label: "Actual / Historical",
          data: data.chart.actual,
          borderColor: "#2563eb",
          backgroundColor: "rgba(37, 99, 235, 0.12)",
          fill: true,
          tension: 0.3,
          borderWidth: 2.5,
        },
        {
          label: "AI Predicted",
          data: data.chart.predicted,
          borderColor: "#7c3aed",
          backgroundColor: "rgba(124, 58, 237, 0.14)",
          borderDash: [7, 5],
          fill: true,
          tension: 0.3,
          borderWidth: 2.5,
        },
      ],
    },
    options: { responsive: true, maintainAspectRatio: false, spanGaps: false },
  });

  const insightsEl = document.getElementById("predInsightsList");
  insightsEl.innerHTML = data.insights
    .map(
      (msg) => `
      <li style="padding:11px 13px;background:#f8fafc;border-radius:10px;border-left:4px solid var(--accent-purple);font-size:0.86rem;">
        ${msg}
      </li>`
    )
    .join("");

  const tbody = document.getElementById("zoneForecastTable");
  tbody.innerHTML = data.zone_forecasts
    .map((z) => {
      const h15 = z.horizons["15"];
      const h30 = z.horizons["30"];
      const h60 = z.horizons["60"];
      const deltaStr = z.delta_30 >= 0 ? `+${z.delta_30}` : `${z.delta_30}`;
      return `
        <tr>
          <td><strong>${z.zone_name}</strong></td>
          <td>${z.current_occupancy} / ${z.max_capacity} (${z.current_pct}%)</td>
          <td>${h15.predicted_count} (${h15.predicted_pct}%)</td>
          <td><strong>${h30.predicted_count}</strong> (${h30.predicted_pct}%)</td>
          <td>${h60.predicted_count} (${h60.predicted_pct}%)</td>
          <td><span class="delta-pill ${z.delta_30 > 0 ? "delta-down" : "delta-up"}">${deltaStr}</span></td>
          <td><span class="badge ${statusBadgeClass(h30.risk_level)}">${h30.risk_level}</span></td>
        </tr>`;
    })
    .join("");
}

async function loadPredictions() {
  try {
    const data = await apiFetch("/api/predictions");
    renderPredictionData(data);
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("generatePredBtn").addEventListener("click", async () => {
    try {
      const data = await apiFetch("/api/predictions/generate", {
        method: "POST",
        body: JSON.stringify({}),
      });
      renderPredictionData(data);
      showToast("ML prediction model refreshed and persisted.", "success");
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  loadPredictions();
});
