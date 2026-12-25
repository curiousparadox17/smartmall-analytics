let zoneDetailChart = null;
let cachedZones = [];

async function loadZones() {
  const floor = document.getElementById("floorFilter").value;
  const status = document.getElementById("statusFilter").value;
  const search = document.getElementById("zoneSearch").value.trim();

  const params = new URLSearchParams({ floor, status, search });
  try {
    const data = await apiFetch(`/api/zones?${params.toString()}`);
    cachedZones = data.zones;
    document.getElementById("zonesCountBadge").textContent = `${data.total} Zones`;

    const tbody = document.getElementById("zonesTableBody");
    if (!data.zones.length) {
      tbody.innerHTML = `<tr><td colspan="9" style="text-align:center;color:var(--text-muted);">No zones match the selected filters.</td></tr>`;
      return;
    }

    tbody.innerHTML = data.zones
      .map(
        (z) => `
        <tr style="cursor:pointer;" onclick="openZoneDetails(${z.id})">
          <td><code>${z.zone_code}</code></td>
          <td><strong>${z.name}</strong></td>
          <td>${z.floor_label}</td>
          <td>${z.max_capacity}</td>
          <td>${z.current_occupancy}</td>
          <td style="min-width:140px;">
            <div style="display:flex;justify-content:space-between;font-size:0.78rem;margin-bottom:4px;">
              <span>${z.occupancy_pct}%</span>
            </div>
            <div class="progress-track">
              <div class="progress-fill ${progressFillClass(z.status)}" style="width:${Math.min(100, z.occupancy_pct)}%"></div>
            </div>
          </td>
          <td>${z.assigned_staff}</td>
          <td><span class="badge ${statusBadgeClass(z.status)}">${z.status}</span></td>
          <td onclick="event.stopPropagation()">
            <div class="btn-group">
              <button class="btn btn-sm btn-outline" aria-label="Edit ${z.name}" title="Edit zone" onclick="openEditZone(${z.id})"><i class="bi bi-pencil" aria-hidden="true"></i></button>
              <button class="btn btn-sm btn-danger" aria-label="Delete ${z.name}" title="Delete zone" onclick="deleteZone(${z.id}, '${z.name.replace(/'/g, "\\'")}')"><i class="bi bi-trash" aria-hidden="true"></i></button>
            </div>
          </td>
        </tr>`
      )
      .join("");
  } catch (err) {
    showToast(err.message, "error");
  }
}

function openAddZone() {
  document.getElementById("zoneModalTitle").textContent = "Add Mall Zone";
  document.getElementById("editZoneId").value = "";
  document.getElementById("zoneForm").reset();
  document.getElementById("zoneFloorInput").value = "0";
  document.getElementById("zoneCapacityInput").value = "180";
  document.getElementById("zoneOccupancyInput").value = "40";
  document.getElementById("zoneStaffInput").value = "2";
  document.getElementById("zoneFormModal").classList.add("open");
}

function openEditZone(id) {
  const z = cachedZones.find((item) => item.id === id);
  if (!z) return;
  document.getElementById("zoneModalTitle").textContent = `Edit Zone: ${z.name}`;
  document.getElementById("editZoneId").value = z.id;
  document.getElementById("zoneNameInput").value = z.name;
  document.getElementById("zoneFloorInput").value = String(z.floor);
  document.getElementById("zoneCapacityInput").value = z.max_capacity;
  document.getElementById("zoneOccupancyInput").value = z.current_occupancy;
  document.getElementById("zoneStaffInput").value = z.assigned_staff;
  document.getElementById("zoneCategoryInput").value = z.category || "Retail";
  document.getElementById("zoneFormModal").classList.add("open");
}

async function deleteZone(id, name) {
  if (!confirm(`Delete zone "${name}" and its historical records?`)) return;
  try {
    await apiFetch(`/api/zones/${id}`, { method: "DELETE" });
    showToast(`Zone "${name}" deleted.`, "success");
    loadZones();
  } catch (err) {
    showToast(err.message, "error");
  }
}

async function openZoneDetails(id) {
  try {
    const data = await apiFetch(`/api/zones/${id}/details`);
    const z = data.zone;
    document.getElementById("detailZoneTitle").textContent = `${z.name} (${z.zone_code})`;
    document.getElementById("detailZoneMeta").textContent = `${z.floor_label} | Capacity: ${z.max_capacity} | Staff: ${z.assigned_staff} | Status: ${z.status}`;
    document.getElementById("detailCurrOcc").textContent = `${z.current_occupancy} (${z.occupancy_pct}%)`;
    document.getElementById("detailAvgOcc").textContent = data.stats.avg_occupancy_24h;
    document.getElementById("detailPeakOcc").textContent = data.stats.peak_occupancy_24h;

    const ctx = document.getElementById("zoneDetailChart");
    if (zoneDetailChart) zoneDetailChart.destroy();
    zoneDetailChart = new Chart(ctx, {
      type: "line",
      data: {
        labels: data.trend.labels,
        datasets: [
          {
            label: "Occupancy",
            data: data.trend.values,
            borderColor: "#2563eb",
            backgroundColor: "rgba(37, 99, 235, 0.14)",
            fill: true,
            tension: 0.35,
          },
        ],
      },
      options: { responsive: true, maintainAspectRatio: false },
    });

    document.getElementById("zoneDetailModal").classList.add("open");
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.addEventListener("DOMContentLoaded", () => {
  const urlParams = new URLSearchParams(window.location.search);
  if (urlParams.get("search")) {
    document.getElementById("zoneSearch").value = urlParams.get("search");
  }

  document.getElementById("openAddZoneBtn").addEventListener("click", openAddZone);
  document.getElementById("closeZoneModalBtn").addEventListener("click", () =>
    document.getElementById("zoneFormModal").classList.remove("open")
  );
  document.getElementById("cancelZoneModalBtn").addEventListener("click", () =>
    document.getElementById("zoneFormModal").classList.remove("open")
  );
  document.getElementById("closeDetailModalBtn").addEventListener("click", () =>
    document.getElementById("zoneDetailModal").classList.remove("open")
  );

  document.getElementById("zoneForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const id = document.getElementById("editZoneId").value;
    const payload = {
      name: document.getElementById("zoneNameInput").value.trim(),
      floor: Number(document.getElementById("zoneFloorInput").value),
      max_capacity: Number(document.getElementById("zoneCapacityInput").value),
      current_occupancy: Number(document.getElementById("zoneOccupancyInput").value),
      assigned_staff: Number(document.getElementById("zoneStaffInput").value),
      category: document.getElementById("zoneCategoryInput").value,
    };

    try {
      if (id) {
        await apiFetch(`/api/zones/${id}`, { method: "PUT", body: JSON.stringify(payload) });
        showToast("Zone updated successfully.", "success");
      } else {
        await apiFetch("/api/zones", { method: "POST", body: JSON.stringify(payload) });
        showToast("New mall zone added.", "success");
      }
      document.getElementById("zoneFormModal").classList.remove("open");
      loadZones();
    } catch (err) {
      showToast(err.message, "error");
    }
  });

  ["zoneSearch", "floorFilter", "statusFilter"].forEach((elId) => {
    document.getElementById(elId).addEventListener("input", loadZones);
    document.getElementById(elId).addEventListener("change", loadZones);
  });

  document.getElementById("resetZoneFiltersBtn").addEventListener("click", () => {
    document.getElementById("zoneSearch").value = "";
    document.getElementById("floorFilter").value = "all";
    document.getElementById("statusFilter").value = "all";
    loadZones();
  });

  loadZones();
  window.addEventListener("smartmall:refresh", loadZones);
});
