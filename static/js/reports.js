let reportChart = null;

function getReportQueryParams() {
  const params = new URLSearchParams({
    type: document.getElementById("reportTypeSelect").value,
  });
  const s = document.getElementById("reportStartDate").value;
  const e = document.getElementById("reportEndDate").value;
  if (s) params.set("start_date", s);
  if (e) params.set("end_date", e);
  return params.toString();
}

async function loadReport() {
  try {
    const data = await apiFetch(`/api/reports?${getReportQueryParams()}`);
    document.getElementById("reportTitle").textContent = data.title;
    document.getElementById("reportMeta").textContent = `${data.date_range} | Source: ${data.data_mode} | Generated: ${data.generated_at}`;

    const summaryEl = document.getElementById("reportSummaryGrid");
    summaryEl.innerHTML = Object.entries(data.summary)
      .map(
        ([k, v]) => `
        <div class="card kpi-card">
          <div class="kpi-label">${k}</div>
          <div class="kpi-value" style="font-size:1.55rem;">${v}</div>
        </div>`
      )
      .join("");

    document.getElementById("reportTableHead").innerHTML = `<tr>${data.columns.map((c) => `<th>${c}</th>`).join("")}</tr>`;
    const tbody = document.getElementById("reportTableBody");
    if (!data.rows.length) {
      tbody.innerHTML = `<tr><td colspan="${data.columns.length}" style="text-align:center;color:var(--text-muted);">No records found for this date range.</td></tr>`;
    } else {
      tbody.innerHTML = data.rows
        .map((r) => `<tr>${r.map((cell) => `<td>${cell}</td>`).join("")}</tr>`)
        .join("");
    }

    const ctx = document.getElementById("reportChart");
    if (reportChart) reportChart.destroy();
    reportChart = new Chart(ctx, {
      type: "bar",
      data: {
        labels: data.chart.labels.slice(-20),
        datasets: [{
          label: data.title,
          data: data.chart.values.slice(-20),
          backgroundColor: "#2563eb",
          borderRadius: 5,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("generateReportBtn").addEventListener("click", loadReport);
  document.getElementById("reportTypeSelect").addEventListener("change", loadReport);

  document.getElementById("downloadCsvBtn").addEventListener("click", () => {
    window.location.href = `/api/reports/export/csv?${getReportQueryParams()}`;
  });
  document.getElementById("downloadPdfBtn").addEventListener("click", () => {
    window.location.href = `/api/reports/export/pdf?${getReportQueryParams()}`;
  });

  loadReport();
});
