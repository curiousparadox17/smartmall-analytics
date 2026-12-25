async function apiFetch(url, options = {}) {
  const opts = {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  };
  if (options.body instanceof FormData) {
    delete opts.headers["Content-Type"];
  }
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

function showToast(message, type = "info") {
  const stack = document.getElementById("toastStack");
  if (!stack) return;
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = message;
  stack.appendChild(el);
  setTimeout(() => el.remove(), 3800);
}

function statusBadgeClass(status) {
  const s = (status || "").toLowerCase();
  if (s === "critical") return "badge-critical";
  if (s === "high" || s === "warning") return "badge-high";
  if (s === "moderate") return "badge-moderate";
  return "badge-low";
}

function progressFillClass(status) {
  const s = (status || "").toLowerCase();
  if (s === "critical") return "fill-critical";
  if (s === "high" || s === "warning") return "fill-high";
  if (s === "moderate") return "fill-moderate";
  return "fill-low";
}

function updateClock() {
  const el = document.getElementById("liveClock");
  if (!el) return;
  const now = new Date();
  el.textContent = now.toLocaleString("en-US", {
    weekday: "short",
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function applySystemStatusToTopbar(status) {
  const count = status.unread_alerts || 0;
  const topBadge = document.getElementById("topbarAlertCount");
  const sideBadge = document.getElementById("sidebarAlertBadge");
  [topBadge, sideBadge].forEach((b) => {
    if (!b) return;
    if (count > 0) {
      b.style.display = "inline-grid";
      b.textContent = count;
    } else {
      b.style.display = "none";
    }
  });

  const modeBtn = document.getElementById("modeSwitchBtn");
  const modeText = document.getElementById("modeBadgeText");
  if (modeBtn && modeText && status.operation_mode) {
    const isDemo = status.operation_mode === "DEMO";
    modeBtn.className = `mode-badge-btn ${isDemo ? "demo" : "live"}`;
    modeText.textContent = isDemo ? "DEMO MODE" : "LIVE CAMERA MODE";
    modeBtn.dataset.mode = status.operation_mode;
  }

  const sideName = document.getElementById("sidebarMallName");
  if (sideName && status.mall_name) sideName.textContent = status.mall_name;
}

async function syncSystemStatus() {
  try {
    const status = await apiFetch("/api/system/status");
    applySystemStatusToTopbar(status);
  } catch (err) {
    // Ignore transient polling failures
  }
}

document.addEventListener("DOMContentLoaded", () => {
  updateClock();
  setInterval(updateClock, 1000);
  if (window.location.pathname !== "/" && window.location.pathname !== "/dashboard") {
    syncSystemStatus();
  }
  setInterval(() => {
    if (!document.hidden) syncSystemStatus();
  }, 30000);

  const mobileBtn = document.getElementById("mobileMenuBtn");
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebarBackdrop");
  const closeSidebar = () => {
    if (!sidebar) return;
    sidebar.classList.remove("open");
    if (backdrop) backdrop.classList.remove("open");
    if (mobileBtn) mobileBtn.setAttribute("aria-expanded", "false");
  };
  if (mobileBtn && sidebar) {
    mobileBtn.addEventListener("click", () => {
      const opening = !sidebar.classList.contains("open");
      sidebar.classList.toggle("open", opening);
      if (backdrop) backdrop.classList.toggle("open", opening);
      mobileBtn.setAttribute("aria-expanded", opening ? "true" : "false");
    });
  }
  if (backdrop) {
    backdrop.addEventListener("click", closeSidebar);
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      closeSidebar();
      document.querySelectorAll(".modal-backdrop.open").forEach((m) => m.classList.remove("open"));
    }
  });

  const modeBtn = document.getElementById("modeSwitchBtn");
  if (modeBtn) {
    modeBtn.addEventListener("click", async () => {
      const current = modeBtn.dataset.mode || "DEMO";
      const next = current === "DEMO" ? "LIVE_CAMERA" : "DEMO";
      try {
        await apiFetch("/api/system/mode", {
          method: "POST",
          body: JSON.stringify({ mode: next }),
        });
        await syncSystemStatus();
        showToast(`Switched to ${next === "DEMO" ? "DEMO MODE" : "LIVE CAMERA MODE"}`, "success");
        window.dispatchEvent(new CustomEvent("smartmall:refresh"));
      } catch (e) {
        showToast(e.message, "error");
      }
    });
  }

  const tickBtn = document.getElementById("demoTickBtn");
  if (tickBtn) {
    tickBtn.addEventListener("click", async () => {
      try {
        const res = await apiFetch("/api/demo/tick", {
          method: "POST",
          body: JSON.stringify({ force: true }),
        });
        showToast(
          `Simulation tick: +${res.entries_added} entries, +${res.exits_added} exits`,
          "success"
        );
        await syncSystemStatus();
        window.dispatchEvent(new CustomEvent("smartmall:refresh"));
      } catch (e) {
        showToast(e.message, "error");
      }
    });
  }

  const searchInput = document.getElementById("globalSearchInput");
  if (searchInput) {
    searchInput.addEventListener("keydown", (e) => {
      if (e.key !== "Enter") return;
      const q = searchInput.value.trim().toLowerCase();
      if (!q) return;
      const routes = {
        dashboard: "/dashboard",
        live: "/monitoring",
        camera: "/monitoring",
        zone: "/zones",
        analytics: "/analytics",
        predict: "/predictions",
        queue: "/queues",
        staff: "/staff",
        alert: "/alerts",
        report: "/reports",
        setting: "/settings",
      };
      for (const [key, path] of Object.entries(routes)) {
        if (q.includes(key)) {
          window.location.href = path;
          return;
        }
      }
      window.location.href = `/zones?search=${encodeURIComponent(q)}`;
    });
  }
});
