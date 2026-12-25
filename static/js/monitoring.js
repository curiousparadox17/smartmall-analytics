let monitorPollTimer = null;

function scheduleMonitoringPoll(isRunning) {
  if (monitorPollTimer) clearTimeout(monitorPollTimer);
  const delay = isRunning ? 1500 : 12000;
  monitorPollTimer = setTimeout(() => {
    if (!document.hidden) {
      refreshMonitoringStats();
    } else {
      scheduleMonitoringPoll(isRunning);
    }
  }, delay);
}

async function refreshMonitoringStats() {
  let isRunning = false;
  try {
    const s = await apiFetch("/api/monitoring/status");
    isRunning = Boolean(s.running);
    document.getElementById("cvDetected").textContent = s.current_detected;
    document.getElementById("cvEntries").textContent = s.entry_count;
    document.getElementById("cvExits").textContent = s.exit_count;
    document.getElementById("cvAvgOcc").textContent = s.avg_occupancy;
    document.getElementById("cvEngineName").textContent = s.detector_engine;
    document.getElementById("cvSourceLabel").textContent = s.source_label;
    document.getElementById("cvProcStatus").textContent = s.processing_status;
    document.getElementById("cvProcStatus").className = `badge ${s.running ? "badge-low" : "badge-moderate"}`;

    const modePill = document.getElementById("cvModePill");
    modePill.textContent = s.mode;
    modePill.className = `badge ${s.mode === "DEMO MODE" ? "badge-moderate" : "badge-low"}`;

    const errEl = document.getElementById("cvErrorMsg");
    if (s.last_error) {
      errEl.style.display = "block";
      errEl.textContent = s.last_error;
    } else {
      errEl.style.display = "none";
    }

    const tbody = document.getElementById("cameraListTable");
    if (tbody && s.cameras) {
      tbody.innerHTML = s.cameras
        .map(
          (c) => `
          <tr>
            <td><strong>${c.camera_code}</strong></td>
            <td>${c.name}</td>
            <td>${c.zone_name}</td>
            <td><span class="badge ${c.status === "Active" ? "badge-low" : c.status === "Standby" ? "badge-moderate" : "badge-critical"}">${c.status}</span></td>
          </tr>`
        )
        .join("");
    }
  } catch (err) {
    // ignore transient poll errors
  } finally {
    scheduleMonitoringPoll(isRunning);
  }
}

async function startStream(sourceType) {
  try {
    const res = await apiFetch("/api/monitoring/start", {
      method: "POST",
      body: JSON.stringify({ source_type: sourceType }),
    });
    showToast(res.message, "success");
    // Bust cache on MJPEG img element
    document.getElementById("cvVideoFeed").src = `/api/monitoring/feed?t=${Date.now()}`;
    await refreshMonitoringStats();
  } catch (err) {
    showToast(err.message, "error");
    await refreshMonitoringStats();
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("startDemoVideoBtn").addEventListener("click", () => startStream("sample"));
  document.getElementById("startWebcamBtn").addEventListener("click", () => startStream("webcam"));

  document.getElementById("stopMonitoringBtn").addEventListener("click", async () => {
    try {
      await apiFetch("/api/monitoring/stop", { method: "POST" });
      showToast("Monitoring stopped.", "info");
      await refreshMonitoringStats();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  document.getElementById("uploadVideoForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = document.getElementById("videoFileInput");
    if (!input.files || !input.files.length) {
      showToast("Please select a CCTV video file first.", "error");
      return;
    }
    const formData = new FormData();
    formData.append("video", input.files[0]);
    try {
      const res = await apiFetch("/api/monitoring/upload", {
        method: "POST",
        body: formData,
      });
      showToast(res.message, "success");
      document.getElementById("cvVideoFeed").src = `/api/monitoring/feed?t=${Date.now()}`;
      await refreshMonitoringStats();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  refreshMonitoringStats();
});
