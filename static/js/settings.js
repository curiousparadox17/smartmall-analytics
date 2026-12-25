async function loadSettings() {
  try {
    const data = await apiFetch("/api/settings");
    const s = data.settings;
    document.getElementById("setMallName").value = s.mall_name || "SmartMall Analytics";
    document.getElementById("setOperationMode").value = s.operation_mode || "DEMO";
    document.getElementById("setCameraSource").value = s.camera_default_source || "sample";
    document.getElementById("setModThresh").value = s.moderate_threshold || 50;
    document.getElementById("setHighThresh").value = s.high_threshold || 70;
    document.getElementById("setCritThresh").value = s.critical_threshold || 90;
    document.getElementById("setQueueThresh").value = s.queue_wait_threshold || 10;
    document.getElementById("setStaffRatio").value = s.staff_ratio || 25;

    document.getElementById("settingsCamerasBody").innerHTML = data.cameras
      .map(
        (c) => `
        <tr data-cam-id="${c.id}">
          <td><code>${c.camera_code}</code></td>
          <td>${c.name}</td>
          <td><input type="text" class="form-control cam-src-input" value="${c.stream_source}" style="padding:6px;" /></td>
          <td>
            <select class="form-control cam-status-input" style="padding:6px;">
              <option value="Active" ${c.status === "Active" ? "selected" : ""}>Active</option>
              <option value="Standby" ${c.status === "Standby" ? "selected" : ""}>Standby</option>
              <option value="Offline" ${c.status === "Offline" ? "selected" : ""}>Offline</option>
            </select>
          </td>
        </tr>`
      )
      .join("");

    document.getElementById("settingsZonesBody").innerHTML = data.zones
      .map(
        (z) => `
        <tr data-zone-id="${z.id}">
          <td><strong>${z.name}</strong></td>
          <td><input type="number" class="form-control zone-cap-input" min="1" value="${z.max_capacity}" style="max-width:140px;padding:6px;" /></td>
          <td><input type="number" class="form-control zone-minstaff-input" min="0" value="${z.min_staff}" style="max-width:140px;padding:6px;" /></td>
        </tr>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("saveSettingsBtn").addEventListener("click", async () => {
    const settingsPayload = {
      mall_name: document.getElementById("setMallName").value.trim(),
      operation_mode: document.getElementById("setOperationMode").value,
      camera_default_source: document.getElementById("setCameraSource").value,
      moderate_threshold: Number(document.getElementById("setModThresh").value),
      high_threshold: Number(document.getElementById("setHighThresh").value),
      critical_threshold: Number(document.getElementById("setCritThresh").value),
      queue_wait_threshold: Number(document.getElementById("setQueueThresh").value),
      staff_ratio: Number(document.getElementById("setStaffRatio").value),
    };

    const cameras = Array.from(document.querySelectorAll("#settingsCamerasBody tr")).map((row) => ({
      id: Number(row.dataset.camId),
      stream_source: row.querySelector(".cam-src-input").value,
      status: row.querySelector(".cam-status-input").value,
    }));

    const zones = Array.from(document.querySelectorAll("#settingsZonesBody tr")).map((row) => ({
      id: Number(row.dataset.zoneId),
      max_capacity: Number(row.querySelector(".zone-cap-input").value),
      min_staff: Number(row.querySelector(".zone-minstaff-input").value),
    }));

    try {
      await apiFetch("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ settings: settingsPayload, cameras, zones }),
      });
      showToast("All settings saved and thresholds re-evaluated.", "success");
      syncSystemStatus();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  loadSettings();
});
