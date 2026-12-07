const state = {
  products: [],
  targets: [],
  schedules: [],
  platforms: [],
  preferences: {},
  igInsights: null,
  currentMediaPaths: [],
  previewProductId: null,
};

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function toast(message) {
  const container = document.getElementById("toast-container");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  container.appendChild(el);
  setTimeout(() => el.remove(), 3600);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Request failed (${res.status})`);
  }
  return data;
}

function switchTab(tabName) {
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tabName}`);
  });
  const activeBtn = document.querySelector(`.nav-btn[data-tab="${tabName}"]`);
  if (activeBtn) {
    document.getElementById("page-title").textContent = activeBtn.textContent;
  }
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

document.querySelectorAll("[data-jump]").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.jump));
});

async function refreshAll() {
  const [overview, products, targets, schedules, platforms, insights, logs] = await Promise.all([
    api("/api/overview"),
    api("/api/products"),
    api("/api/targets"),
    api("/api/schedules"),
    api("/api/platforms"),
    api("/api/instagram/insights?refresh=false"),
    api("/api/logs?limit=100"),
  ]);

  state.products = products;
  state.targets = targets;
  state.schedules = schedules;
  state.platforms = platforms;
  state.preferences = overview.preferences;
  state.igInsights = insights;

  renderOverview(overview);
  renderProductSelects();
  renderTargetChecklists();
  renderProductsList();
  renderSchedulesList();
  renderIgInsights(insights);
  renderTargetsList();
  renderPlatforms(platforms);
  renderLogs(logs);
}

function renderOverview(overview) {
  const dry = Boolean(overview.dry_run);
  document.getElementById("global-dry-run").checked = dry;
  const badge = document.getElementById("mode-badge");
  badge.textContent = dry ? "DRY-RUN" : "LIVE";
  badge.className = `badge ${dry ? "badge-dry" : "badge-live"}`;

  document.getElementById("topbar-tz").textContent = overview.preferences.timezone || "Africa/Lagos";
  document.getElementById("topbar-ig-peak").textContent = overview.ig_peak.recommended_time || "20:00";

  document.getElementById("stat-products").textContent = overview.counts.products;
  document.getElementById("stat-targets").textContent = overview.counts.targets;
  document.getElementById("stat-schedules").textContent = overview.counts.active_schedules;
  document.getElementById("stat-logs").textContent = overview.counts.posts_logged;

  document.getElementById("pref-timezone").value = overview.preferences.timezone || "";
  document.getElementById("pref-public-url").value = overview.preferences.public_base_url || "";

  const box = document.getElementById("overview-logs");
  if (!overview.recent_logs.length) {
    box.innerHTML = `<p class="muted">No posts yet. Load the sample bag campaign or add a product to test.</p>`;
    return;
  }
  box.innerHTML = overview.recent_logs
    .map(
      (l) => `
      <div class="item-card">
        <div>
          <div><strong>${escapeHtml(l.product_name || "Product #" + l.product_id)}</strong>
            <span class="badge badge-plat">${escapeHtml(l.platform)}</span>
            <span class="badge ${l.status === "failed" ? "badge-failed" : l.status === "dry_run" ? "badge-dry" : "badge-success"}">${escapeHtml(l.status)}</span>
          </div>
          <div class="muted small">Target: ${escapeHtml(l.target_name)} (${escapeHtml(l.target_identifier)})</div>
          ${l.error_message ? `<div class="small" style="color:#fca5a5;">${escapeHtml(l.error_message)}</div>` : ""}
        </div>
        <div class="muted small">${escapeHtml(l.created_at)}</div>
      </div>`
    )
    .join("");
}

function renderProductSelects() {
  const options = state.products.length
    ? state.products.map((p) => `<option value="${p.id}">${escapeHtml(p.name)} (${escapeHtml(p.currency)} ${p.price})</option>`).join("")
    : `<option value="">-- Add a product first --</option>`;
  document.getElementById("qp-product").innerHTML = options;
  document.getElementById("sched-product").innerHTML = options;
}

function getCheckedValues(containerId) {
  return Array.from(document.querySelectorAll(`#${containerId} input[type="checkbox"]:checked`)).map((el) => el.value);
}

function renderTargetChecklists() {
  const renderFor = (platContainerId, listContainerId) => {
    const selectedPlats = new Set(getCheckedValues(platContainerId));
    const filtered = state.targets.filter((t) => selectedPlats.has(t.platform));
    const el = document.getElementById(listContainerId);
    if (!filtered.length) {
      el.innerHTML = `<span class="muted small">No saved targets for selected platforms yet (will use platform defaults).</span>`;
      return;
    }
    el.innerHTML = filtered
      .map(
        (t) => `
        <label class="switch-row">
          <input type="checkbox" value="${t.id}" ${t.selected_by_default ? "checked" : ""} />
          <span><span class="badge badge-plat">${escapeHtml(t.platform)}</span> ${escapeHtml(t.name)} <span class="muted small">(${escapeHtml(t.target_identifier)})</span></span>
        </label>`
      )
      .join("");
  };

  renderFor("qp-platforms", "qp-targets-list");
  renderFor("sched-platforms", "sched-targets-list");
}

document.getElementById("qp-platforms").addEventListener("change", renderTargetChecklists);
document.getElementById("sched-platforms").addEventListener("change", renderTargetChecklists);

function renderMediaPreview() {
  const el = document.getElementById("prod-media-preview");
  el.innerHTML = state.currentMediaPaths
    .map(
      (path, idx) => `
      <div class="media-thumb">
        <img src="${escapeHtml(path)}" alt="Product photo" />
        <button type="button" title="Remove" onclick="removeMediaAt(${idx})">&times;</button>
      </div>`
    )
    .join("");
}

window.removeMediaAt = function (idx) {
  state.currentMediaPaths.splice(idx, 1);
  renderMediaPreview();
};

function renderProductsList() {
  const el = document.getElementById("products-list");
  if (!state.products.length) {
    el.innerHTML = `<p class="muted">No products yet. Add your first product on the left.</p>`;
    return;
  }
  el.innerHTML = state.products
    .map(
      (p) => `
      <div class="item-card">
        <div>
          <div><strong>${escapeHtml(p.name)}</strong> <span class="badge badge-plat">${escapeHtml(p.category)}</span></div>
          <div class="small">${escapeHtml(p.currency)} ${p.price} &bull; Colors: ${escapeHtml((p.colors || []).join(", ") || "N/A")} &bull; Photos: ${(p.media_paths || []).length}</div>
        </div>
        <div class="item-actions">
          <button class="btn btn-secondary btn-sm" onclick="previewProduct(${p.id})">Preview</button>
          <button class="btn btn-secondary btn-sm" onclick="editProduct(${p.id})">Edit</button>
          <button class="btn btn-danger btn-sm" onclick="deleteProduct(${p.id})">Delete</button>
        </div>
      </div>`
    )
    .join("");
}

window.previewProduct = async function (productId) {
  state.previewProductId = productId;
  const platform = document.getElementById("preview-platform-select").value;
  try {
    const res = await api(`/api/products/${productId}/preview-caption?platform=${encodeURIComponent(platform)}`, {
      method: "POST",
    });
    document.getElementById("caption-preview-box").textContent = res.caption;
  } catch (err) {
    toast(err.message);
  }
};

document.getElementById("preview-platform-select").addEventListener("change", () => {
  if (state.previewProductId) {
    window.previewProduct(state.previewProductId);
  }
});

window.editProduct = function (productId) {
  const p = state.products.find((x) => x.id === productId);
  if (!p) return;
  document.getElementById("product-form-title").textContent = `Edit: ${p.name}`;
  document.getElementById("prod-id").value = p.id;
  document.getElementById("prod-name").value = p.name;
  document.getElementById("prod-category").value = p.category;
  document.getElementById("prod-price").value = p.price;
  document.getElementById("prod-currency").value = p.currency;
  document.getElementById("prod-colors").value = (p.colors || []).join(", ");
  document.getElementById("prod-specs").value = p.specifications || "";
  document.getElementById("prod-desc").value = p.description || "";
  document.getElementById("prod-hashtags").value = p.hashtags || "";
  state.currentMediaPaths = [...(p.media_paths || [])];
  renderMediaPreview();
  window.previewProduct(productId);
};

window.deleteProduct = async function (productId) {
  try {
    await api(`/api/products/${productId}`, { method: "DELETE" });
    toast("Product deleted.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

function resetProductForm() {
  document.getElementById("product-form-title").textContent = "Add Product";
  document.getElementById("product-form").reset();
  document.getElementById("prod-id").value = "";
  state.currentMediaPaths = [];
  renderMediaPreview();
}

document.getElementById("product-reset-btn").addEventListener("click", resetProductForm);

document.getElementById("prod-upload-btn").addEventListener("click", async () => {
  const input = document.getElementById("prod-file-input");
  if (!input.files.length) {
    toast("Choose at least one image file first.");
    return;
  }
  const formData = new FormData();
  for (const file of input.files) {
    formData.append("files", file);
  }
  try {
    const res = await api("/api/products/upload-images", { method: "POST", body: formData });
    state.currentMediaPaths.push(...res.media_paths);
    renderMediaPreview();
    input.value = "";
    toast(`Uploaded ${res.media_paths.length} image(s).`);
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("product-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("prod-id").value;
  const payload = {
    name: document.getElementById("prod-name").value.trim(),
    category: document.getElementById("prod-category").value.trim() || "General",
    price: Number(document.getElementById("prod-price").value || 0),
    currency: document.getElementById("prod-currency").value,
    colors: document
      .getElementById("prod-colors")
      .value.split(",")
      .map((s) => s.trim())
      .filter(Boolean),
    specifications: document.getElementById("prod-specs").value,
    description: document.getElementById("prod-desc").value,
    hashtags: document.getElementById("prod-hashtags").value.trim(),
    media_paths: state.currentMediaPaths,
  };

  try {
    if (id) {
      await api(`/api/products/${id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast("Product updated.");
    } else {
      await api("/api/products", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      toast("Product added to catalog.");
    }
    resetProductForm();
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

function renderIgInsights(insights) {
  if (!insights) return;
  const srcBadge = document.getElementById("ig-source-badge");
  srcBadge.textContent = insights.source === "live_api" ? "Live IG Insights" : "Simulated Curve";
  srcBadge.className = `badge ${insights.source === "live_api" ? "badge-live" : "badge-dry"}`;

  document.getElementById("ig-best-time").textContent = insights.recommended_time;
  const topText = (insights.top_hours || [])
    .slice(0, 4)
    .map((h) => `${h.label} (${h.active_followers})`)
    .join(" • ");
  document.getElementById("ig-top-hours").textContent = `Top active hours: ${topText}`;

  const hourly = insights.hourly || [];
  const maxVal = Math.max(1, ...hourly.map((h) => h.active_followers));
  const chart = document.getElementById("ig-chart");
  chart.innerHTML = hourly
    .map((h) => {
      const pct = Math.max(4, Math.round((h.active_followers / maxVal) * 100));
      const isPeak = h.hour_of_day === insights.recommended_hour;
      return `
        <div class="ig-bar-wrap" title="${h.label}: ${h.active_followers} active followers">
          <div class="ig-bar ${isPeak ? "peak" : ""}" style="height:${pct}%"></div>
          <span class="ig-bar-label">${h.hour_of_day % 3 === 0 ? h.hour_of_day : ""}</span>
        </div>`;
    })
    .join("");
}

document.getElementById("refresh-ig-btn").addEventListener("click", async () => {
  try {
    const insights = await api("/api/instagram/insights?refresh=true");
    state.igInsights = insights;
    renderIgInsights(insights);
    document.getElementById("topbar-ig-peak").textContent = insights.recommended_time;
    toast(`IG Peak Time refreshed: ${insights.recommended_time}`);
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("sched-mode").addEventListener("change", (e) => {
  const timeInput = document.getElementById("sched-time");
  if (e.target.value === "ig_peak_auto" && state.igInsights) {
    timeInput.value = state.igInsights.recommended_time || "20:00";
    timeInput.disabled = true;
  } else {
    timeInput.disabled = false;
  }
});

function renderSchedulesList() {
  const el = document.getElementById("schedules-list");
  if (!state.schedules.length) {
    el.innerHTML = `<p class="muted">No daily schedules created yet.</p>`;
    return;
  }
  const prodById = Object.fromEntries(state.products.map((p) => [p.id, p.name]));
  el.innerHTML = state.schedules
    .map(
      (s) => `
      <div class="item-card">
        <div>
          <div><strong>${escapeHtml(s.name)}</strong>
            <span class="badge ${s.active ? "badge-success" : "badge-dry"}">${s.active ? "Active" : "Paused"}</span>
          </div>
          <div class="small">Product: ${escapeHtml(prodById[s.product_id] || "#" + s.product_id)}</div>
          <div class="small">Time: <strong>${escapeHtml(s.time_of_day)}</strong> (${escapeHtml(s.schedule_mode === "ig_peak_auto" ? "Auto IG Peak" : "Fixed Daily")})</div>
          <div class="small">Platforms: ${s.platforms.map((p) => `<span class="badge badge-plat">${escapeHtml(p)}</span>`).join(" ")}</div>
          <div class="muted small">Next run: ${escapeHtml(s.next_run_at || "N/A")}</div>
        </div>
        <div class="item-actions">
          <button class="btn btn-success btn-sm" onclick="runScheduleNow(${s.id})">Run Now</button>
          <button class="btn btn-secondary btn-sm" onclick="toggleSchedule(${s.id}, ${!s.active})">${s.active ? "Pause" : "Resume"}</button>
          <button class="btn btn-danger btn-sm" onclick="deleteSchedule(${s.id})">Delete</button>
        </div>
      </div>`
    )
    .join("");
}

window.runScheduleNow = async function (scheduleId) {
  try {
    const res = await api(`/api/schedules/${scheduleId}/run-now`, { method: "POST" });
    toast(`Executed (${res.dry_run ? "DRY-RUN" : "LIVE"}): ${res.succeeded} succeeded, ${res.failed} failed.`);
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

window.toggleSchedule = async function (scheduleId, active) {
  try {
    await api(`/api/schedules/${scheduleId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active }),
    });
    toast(active ? "Schedule resumed." : "Schedule paused.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

window.deleteSchedule = async function (scheduleId) {
  try {
    await api(`/api/schedules/${scheduleId}`, { method: "DELETE" });
    toast("Schedule deleted.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

document.getElementById("schedule-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const productId = Number(document.getElementById("sched-product").value);
  if (!productId) {
    toast("Add and select a product first.");
    return;
  }
  const platforms = getCheckedValues("sched-platforms");
  if (!platforms.length) {
    toast("Select at least one platform.");
    return;
  }
  const targetIds = getCheckedValues("sched-targets-list").map(Number);
  const payload = {
    product_id: productId,
    name: document.getElementById("sched-name").value.trim(),
    platforms,
    target_ids: targetIds,
    schedule_mode: document.getElementById("sched-mode").value,
    time_of_day: document.getElementById("sched-time").value || "08:00",
    days_of_week: ["daily"],
    active: true,
  };
  try {
    await api("/api/schedules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("sched-name").value = "";
    toast("Daily schedule created!");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

function renderTargetsList() {
  const el = document.getElementById("targets-list");
  if (!state.targets.length) {
    el.innerHTML = `<p class="muted">No targets added yet.</p>`;
    return;
  }
  el.innerHTML = state.targets
    .map(
      (t) => `
      <div class="item-card">
        <div>
          <div><span class="badge badge-plat">${escapeHtml(t.platform)}</span> <strong>${escapeHtml(t.name)}</strong></div>
          <div class="small muted">ID: ${escapeHtml(t.target_identifier)} ${t.selected_by_default ? "• Default" : ""}</div>
          ${t.notes ? `<div class="small muted">${escapeHtml(t.notes)}</div>` : ""}
        </div>
        <button class="btn btn-danger btn-sm" onclick="deleteTarget(${t.id})">Remove</button>
      </div>`
    )
    .join("");
}

window.deleteTarget = async function (targetId) {
  try {
    await api(`/api/targets/${targetId}`, { method: "DELETE" });
    toast("Target removed.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

document.getElementById("target-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    platform: document.getElementById("tgt-platform").value,
    name: document.getElementById("tgt-name").value.trim(),
    target_identifier: document.getElementById("tgt-identifier").value.trim(),
    notes: document.getElementById("tgt-notes").value.trim(),
    selected_by_default: document.getElementById("tgt-default").checked,
  };
  try {
    await api("/api/targets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    document.getElementById("target-form").reset();
    toast("Target saved.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("discover-tg-btn").addEventListener("click", async () => {
  try {
    const res = await api("/api/platforms/telegram/discover", { method: "POST" });
    const box = document.getElementById("discovered-chats");
    if (!res.chats.length) {
      box.innerHTML = `<p class="muted small">No recent group updates found. Send a message in the group where your bot is added and scan again.</p>`;
      return;
    }
    box.innerHTML = res.chats
      .map(
        (c) => `
        <div class="item-card">
          <div>
            <strong>${escapeHtml(c.title)}</strong> <span class="badge badge-plat">${escapeHtml(c.type)}</span>
            <div class="small muted">Chat ID: ${escapeHtml(c.chat_id)}</div>
          </div>
          <button class="btn btn-secondary btn-sm" onclick="addDiscoveredTg('${escapeHtml(c.title)}', '${escapeHtml(c.chat_id)}')">Add Group</button>
        </div>`
      )
      .join("");
  } catch (err) {
    toast(err.message);
  }
});

window.addDiscoveredTg = async function (title, chatId) {
  try {
    await api("/api/targets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        platform: "telegram",
        name: title,
        target_identifier: chatId,
        selected_by_default: true,
      }),
    });
    toast(`Added Telegram group "${title}".`);
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

const PLATFORM_FIELD_LABELS = {
  telegram: [
    { key: "bot_token", label: "Bot Token (from @BotFather)", type: "password" },
    { key: "admin_ids", label: "Admin Telegram User IDs (comma-separated)", type: "text" },
  ],
  instagram: [
    { key: "access_token", label: "Meta Graph Access Token", type: "password" },
    { key: "ig_business_account_id", label: "Instagram Business Account ID", type: "text" },
    { key: "graph_api_version", label: "Graph API Version", type: "text" },
  ],
  facebook: [
    { key: "access_token", label: "Facebook Page Access Token", type: "password" },
    { key: "page_id", label: "Facebook Page ID", type: "text" },
    { key: "graph_api_version", label: "Graph API Version", type: "text" },
  ],
  whatsapp: [
    { key: "access_token", label: "WhatsApp Cloud API Access Token", type: "password" },
    { key: "phone_number_id", label: "WhatsApp Phone Number ID", type: "text" },
    { key: "default_template", label: "Default Template Name (optional)", type: "text" },
  ],
};

function renderPlatforms(platforms) {
  const grid = document.getElementById("platforms-grid");
  grid.innerHTML = platforms
    .map((p) => {
      const fields = PLATFORM_FIELD_LABELS[p.platform] || [];
      const inputsHtml = fields
        .map(
          (f) => `
          <label>
            ${escapeHtml(f.label)}
            <input type="${f.type}" data-plat="${p.platform}" data-key="${f.key}" value="${escapeHtml(p.config[f.key] || "")}" />
          </label>`
        )
        .join("");

      return `
        <div class="card">
          <div class="card-header">
            <h3 style="text-transform:capitalize;">${escapeHtml(p.platform)}</h3>
            <label class="switch-row">
              <input type="checkbox" id="plat-enabled-${p.platform}" ${p.enabled ? "checked" : ""} />
              <span>Enabled</span>
            </label>
          </div>
          <div class="form-stack">
            ${inputsHtml}
            <button type="button" class="btn btn-primary" onclick="savePlatform('${p.platform}')">Save ${escapeHtml(p.platform)} Settings</button>
          </div>
        </div>`;
    })
    .join("");
}

window.savePlatform = async function (platform) {
  const enabled = document.getElementById(`plat-enabled-${platform}`).checked;
  const config = {};
  document.querySelectorAll(`[data-plat="${platform}"]`).forEach((input) => {
    config[input.dataset.key] = input.value.trim();
  });
  try {
    await api(`/api/platforms/${platform}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled, config }),
    });
    toast(`${platform.toUpperCase()} settings saved.`);
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
};

function renderLogs(logs) {
  const tbody = document.getElementById("logs-tbody");
  if (!logs.length) {
    tbody.innerHTML = `<tr><td colspan="7" class="muted">No delivery logs recorded yet.</td></tr>`;
    return;
  }
  tbody.innerHTML = logs
    .map(
      (l) => `
      <tr>
        <td class="small">${escapeHtml(l.created_at)}</td>
        <td>${escapeHtml(l.product_name || "#" + l.product_id)}</td>
        <td><span class="badge badge-plat">${escapeHtml(l.platform)}</span></td>
        <td>${escapeHtml(l.target_name)} <span class="muted small">(${escapeHtml(l.target_identifier)})</span></td>
        <td><span class="badge ${l.status === "failed" ? "badge-failed" : l.status === "dry_run" ? "badge-dry" : "badge-success"}">${escapeHtml(l.status)}</span></td>
        <td>${l.media_count}</td>
        <td class="small">${escapeHtml(l.error_message || l.external_post_id || "")}</td>
      </tr>`
    )
    .join("");
}

document.getElementById("refresh-logs-btn").addEventListener("click", refreshAll);

document.getElementById("global-dry-run").addEventListener("change", async (e) => {
  try {
    await api("/api/preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dry_run: e.target.checked }),
    });
    toast(e.target.checked ? "Switched to safe DRY-RUN mode." : "Switched to LIVE posting mode.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("preferences-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/preferences", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        timezone: document.getElementById("pref-timezone").value.trim(),
        public_base_url: document.getElementById("pref-public-url").value.trim(),
      }),
    });
    toast("Global preferences updated.");
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("quick-post-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const productId = Number(document.getElementById("qp-product").value);
  if (!productId) {
    toast("Add a product first.");
    return;
  }
  const platforms = getCheckedValues("qp-platforms");
  if (!platforms.length) {
    toast("Select at least one platform.");
    return;
  }
  const targetIds = getCheckedValues("qp-targets-list").map(Number);
  try {
    const res = await api("/api/publish-now", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        product_id: productId,
        platforms,
        target_ids: targetIds,
        custom_caption_override: document.getElementById("qp-caption").value,
      }),
    });
    toast(`Quick Post complete (${res.dry_run ? "DRY-RUN" : "LIVE"}): ${res.succeeded} succeeded, ${res.failed} failed.`);
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

document.getElementById("seed-demo-btn").addEventListener("click", async () => {
  try {
    const res = await api("/api/seed-demo", { method: "POST" });
    toast(res.seeded ? "Sample bag campaign loaded!" : res.message);
    await refreshAll();
  } catch (err) {
    toast(err.message);
  }
});

refreshAll().catch((err) => toast(`Init error: ${err.message}`));
