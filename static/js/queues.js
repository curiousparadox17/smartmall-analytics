let queueWaitChart = null;
let cachedQueues = [];

function updateFormulaPreview() {
  const ppl = Number(document.getElementById("queuePeopleInput").value || 0);
  const cnt = Math.max(1, Number(document.getElementById("queueCountersInput").value || 1));
  const srv = Number(document.getElementById("queueServiceInput").value || 0);
  const est = ((ppl / cnt) * srv).toFixed(1);
  document.getElementById("queueFormulaPreview").textContent = `(${ppl} / ${cnt}) × ${srv} = ${est} min`;
}

async function loadQueues() {
  try {
    const data = await apiFetch("/api/queues");
    cachedQueues = data.queues;

    const zoneSel = document.getElementById("queueZoneSelect");
    if (zoneSel.options.length === 0 && data.zones) {
      data.zones.forEach((z) => {
        const opt = document.createElement("option");
        opt.value = z.id;
        opt.textContent = z.name;
        zoneSel.appendChild(opt);
      });
    }

    document.getElementById("qTotalPeople").textContent = data.total_queued_people;
    document.getElementById("qAvgWait").textContent = `${data.avg_wait_min} min`;
    document.getElementById("qThreshold").textContent = `${data.wait_threshold_min} min`;
    document.getElementById("qWarnings").textContent = data.warning_count;

    const tbody = document.getElementById("queuesTableBody");
    tbody.innerHTML = data.queues
      .map(
        (q) => `
        <tr>
          <td><strong>${q.queue_name}</strong></td>
          <td>${q.zone_name}</td>
          <td><strong>${q.people_in_queue}</strong></td>
          <td>${q.active_counters}</td>
          <td>${q.avg_service_time_min} min</td>
          <td>
            <strong style="color:${q.exceeds_threshold ? "var(--red)" : "var(--text-primary)"};">
              ${q.estimated_wait_min} min
            </strong>
          </td>
          <td>${q.max_recommended_size}</td>
          <td><span class="badge ${statusBadgeClass(q.status)}">${q.status}</span></td>
          <td><span class="badge badge-purple">${q.data_source}</span></td>
          <td>
            <button class="btn btn-sm btn-outline" onclick="openEditQueue(${q.id})">
              <i class="bi bi-sliders"></i> Configure
            </button>
          </td>
        </tr>`
      )
      .join("");

    const ctx = document.getElementById("queueWaitChart");
    if (queueWaitChart) queueWaitChart.destroy();
    queueWaitChart = new Chart(ctx, {
      type: "bar",
      data: {
        labels: data.queues.map((q) => q.queue_name),
        datasets: [{
          label: "Estimated Wait (min)",
          data: data.queues.map((q) => q.estimated_wait_min),
          backgroundColor: data.queues.map((q) => (q.exceeds_threshold ? "#ef4444" : "#2563eb")),
          borderRadius: 6,
        }],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openAddQueue() {
  document.getElementById("queueModalTitle").textContent = "Add Queue Point";
  document.getElementById("editQueueId").value = "";
  document.getElementById("queueNameInput").readOnly = false;
  document.getElementById("queueNameInput").value = "";
  document.getElementById("queuePeopleInput").value = 10;
  document.getElementById("queueCountersInput").value = 2;
  document.getElementById("queueServiceInput").value = 1.8;
  document.getElementById("queueMaxInput").value = 15;
  updateFormulaPreview();
  document.getElementById("queueModal").classList.add("open");
}

function openEditQueue(id) {
  const q = cachedQueues.find((item) => item.id === id);
  if (!q) return;
  document.getElementById("queueModalTitle").textContent = `Configure: ${q.queue_name}`;
  document.getElementById("editQueueId").value = q.id;
  document.getElementById("queueNameInput").value = q.queue_name;
  document.getElementById("queueNameInput").readOnly = true;
  document.getElementById("queueZoneSelect").value = q.zone_id;
  document.getElementById("queuePeopleInput").value = q.people_in_queue;
  document.getElementById("queueCountersInput").value = q.active_counters;
  document.getElementById("queueServiceInput").value = q.avg_service_time_min;
  document.getElementById("queueMaxInput").value = q.max_recommended_size;
  updateFormulaPreview();
  document.getElementById("queueModal").classList.add("open");
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("openAddQueueBtn").addEventListener("click", openAddQueue);
  document.getElementById("closeQueueModalBtn").addEventListener("click", () =>
    document.getElementById("queueModal").classList.remove("open")
  );
  document.getElementById("cancelQueueModalBtn").addEventListener("click", () =>
    document.getElementById("queueModal").classList.remove("open")
  );

  ["queuePeopleInput", "queueCountersInput", "queueServiceInput"].forEach((id) => {
    document.getElementById(id).addEventListener("input", updateFormulaPreview);
  });

  document.getElementById("queueForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("editQueueId").value;
    const payload = {
      queue_name: document.getElementById("queueNameInput").value.trim(),
      zone_id: Number(document.getElementById("queueZoneSelect").value),
      people_in_queue: Number(document.getElementById("queuePeopleInput").value),
      active_counters: Number(document.getElementById("queueCountersInput").value),
      avg_service_time_min: Number(document.getElementById("queueServiceInput").value),
      max_recommended_size: Number(document.getElementById("queueMaxInput").value),
      data_source: "manual",
    };

    try {
      if (id) {
        await apiFetch(`/api/queues/${id}`, { method: "PUT", body: JSON.stringify(payload) });
      } else {
        await apiFetch("/api/queues", { method: "POST", body: JSON.stringify(payload) });
      }
      document.getElementById("queueModal").classList.remove("open");
      showToast("Queue configuration saved.", "success");
      loadQueues();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  loadQueues();
  window.addEventListener("smartmall:refresh", loadQueues);
});
