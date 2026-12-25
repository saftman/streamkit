(() => {
  "use strict";

  const STORAGE_KEY = "streamkit.dashboard.v1";
  const INGEST_TARGETS = [3952, 3840, 3720];
  const SCENES = [
    { id: "ingest", label: "Ingest", icon: "cam" },
    { id: "low", label: "Ingest Low-bitrate", icon: "bot" },
    { id: "offline", label: "Ingest Offline", icon: "bot" },
    { id: "second", label: "Second Ingest", icon: "image" },
    { id: "brb", label: "BRB", icon: "image" },
  ];
  const PROTOCOLS = ["SRTLA", "SRT", "RTMP", "RTMPS", "Custom"];
  const SAMPLE_COUNT = 60;

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const icon = (name, cls = "") =>
    `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;

  const escapeHtml = (value) =>
    String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  const formatKbps = (value) => `${Number(value).toLocaleString("en-US")} Kbps`;

  function defaultState() {
    return {
      streamLive: false,
      scene: "ingest",
      target: "Twitch",
      ingests: [
        { name: "Main Ingest", live: false, muted: false },
        { name: "Second Ingest", live: false, muted: false },
        { name: "Third Ingest", live: false, muted: false },
      ],
      keys: [
        { proto: "SRTLA", value: "" },
        { proto: "SRTLA", value: "" },
        { proto: "SRTLA", value: "" },
      ],
    };
  }

  function loadState() {
    const base = defaultState();
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return base;
      const saved = JSON.parse(raw);
      if (typeof saved !== "object" || saved === null) return base;
      base.streamLive = Boolean(saved.streamLive);
      if (SCENES.some((s) => s.id === saved.scene)) base.scene = saved.scene;
      const targetSelect = $("#target-select");
      if (targetSelect && $$("option", targetSelect).some((o) => o.value === saved.target)) {
        base.target = saved.target;
      }
      if (Array.isArray(saved.ingests)) {
        base.ingests = base.ingests.map((ing, i) => {
          const old = saved.ingests[i];
          if (!old || typeof old !== "object") return ing;
          return { name: ing.name, live: Boolean(old.live), muted: Boolean(old.muted) };
        });
      }
      if (Array.isArray(saved.keys)) {
        base.keys = base.keys.map((key, i) => {
          const old = saved.keys[i];
          if (!old || typeof old !== "object") return key;
          return {
            proto: PROTOCOLS.includes(old.proto) ? old.proto : key.proto,
            value: typeof old.value === "string" ? old.value : "",
          };
        });
      }
    } catch (err) {
      return base;
    }
    return base;
  }

  let state = loadState();
  const samples = new Array(SAMPLE_COUNT).fill(0);
  let tick = 0;

  function saveState() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
    } catch (err) {
      /* storage can be disabled; the dashboard still works for this session */
    }
  }

  function activeScene() {
    return SCENES.find((s) => s.id === state.scene) || SCENES[0];
  }

  function mainIngestLive() {
    const main = state.ingests[0];
    return state.streamLive && main.live && !main.muted;
  }

  /* ---------- Rendering ---------- */

  function renderIngests() {
    const list = $("#ingest-list");
    list.innerHTML = state.ingests
      .map((ing, i) => {
        const badge = ing.live
          ? `<span class="badge badge-green">${formatKbps(INGEST_TARGETS[i])}</span>`
          : '<span class="badge badge-red">Offline</span>';
        const mic = ing.muted
          ? '<span class="mic is-off" title="Muted">' + icon("mic-off") + "</span>"
          : '<span class="mic is-on" title="Microphone on">' + icon("mic") + "</span>";
        return `
          <div class="ingest" data-i="${i}">
            <div class="ingest-top">
              ${mic}
              <span class="ingest-name">${escapeHtml(ing.name)}</span>
              ${badge}
            </div>
            <div class="ingest-actions">
              <button class="btn btn-blue btn-half${ing.muted ? " is-active" : ""}" data-act="mute" aria-pressed="${ing.muted}">${icon("mic-off")} Mute</button>
              <button class="btn btn-blue btn-half${!ing.muted ? " is-active" : ""}" data-act="unmute" aria-pressed="${!ing.muted}">${icon("mic")} Unmute</button>
              <button class="btn btn-yellow btn-fix" data-act="fix" title="Reconnect this ingest">${icon("wrench")} Fix</button>
            </div>
          </div>`;
      })
      .join("");
  }

  function renderScenes() {
    const list = $("#scene-list");
    list.innerHTML = SCENES.map((scene) => {
      const active = scene.id === state.scene;
      const cls = active ? "btn-green" : "btn-blue";
      const ic = active ? "check" : scene.icon;
      return `<button class="btn ${cls} scene-btn" data-scene="${scene.id}" aria-pressed="${active}">${icon(ic)} ${escapeHtml(scene.label)}</button>`;
    }).join("");
  }

  function renderPreview() {
    const preview = $("#preview");
    const main = state.ingests[0];
    if (mainIngestLive()) {
      preview.classList.add("is-live");
      preview.innerHTML = `
        <div class="preview-live">
          <span class="dot" aria-hidden="true"></span>
          <strong>LIVE</strong>
          <span>${escapeHtml(activeScene().label)} &middot; ${escapeHtml(INGEST_TARGETS[0].toLocaleString("en-US"))} Kbps</span>
        </div>`;
      return;
    }
    preview.classList.remove("is-live");
    const text = state.streamLive && main.muted ? "Main Ingest Muted" : "Ingest Currently Offline";
    preview.innerHTML = `
      <div class="preview-offline">
        ${icon("cam-off", "preview-icon")}
        <span>${text}</span>
      </div>`;
  }

  function setPill(id, text, tone) {
    const el = $(id);
    el.textContent = text;
    el.className = `pill pill-${tone}`;
  }

  function renderStatus() {
    const main = state.ingests[0];
    const live = Boolean(state.streamLive);

    $("#stream-badge").textContent = live ? "Online" : "Offline";
    $("#stream-badge").className = `badge ${live ? "badge-green" : "badge-red"}`;
    $("#scene-badge").textContent = activeScene().label;
    $("#top-streaming").textContent = live ? `Streaming to ${state.target}` : "Not streaming";
    $("#btn-start").disabled = false;
    $("#btn-stop").disabled = false;

    setPill("#pill-stream", live ? "Stream Online" : "Stream Offline", live ? "green" : "red");
    if (main.live) {
      const suffix = main.muted ? " (muted)" : "";
      setPill("#pill-main", `Main Ingest &middot; ${formatKbps(INGEST_TARGETS[0])}${suffix}`.replace("&middot;", "·"), live ? "green" : "gray");
    } else {
      setPill("#pill-main", "Main Ingest Offline", "red");
    }
    setPill("#pill-obs", "OBS not connected", "gray");
  }

  function renderDashboard() {
    renderIngests();
    renderScenes();
    renderPreview();
    renderStatus();
    drawChart();
  }

  /* ---------- Stream keys page ---------- */

  function renderKeys() {
    const list = $("#keys-list");
    list.innerHTML = state.keys
      .map((key, i) => {
        const options = PROTOCOLS.map(
          (p) => `<option value="${p}"${p === key.proto ? " selected" : ""}>${p}</option>`
        ).join("");
        return `
          <div class="key-row" data-i="${i}">
            <div class="key-head">
              <label for="key-${i}">INGEST_${i + 1}</label>
              <select data-proto="${i}" aria-label="Protocol for ingest ${i + 1}">${options}</select>
            </div>
            <div class="key-hint">Paste full URL into your encoder</div>
            <input id="key-${i}" class="key-input" type="password" value="${escapeHtml(key.value)}"
              placeholder="Paste full ${escapeHtml(key.proto)} ingest URL" autocomplete="off" spellcheck="false">
            <div class="key-actions">
              <button class="btn-mini" data-key-act="copy" data-i="${i}">Copy</button>
              <button class="btn-mini" data-key-act="show" data-i="${i}" aria-pressed="false">Show</button>
            </div>
          </div>`;
      })
      .join("");
  }

  async function copyText(text) {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (err) {
      /* fall through to the selection fallback */
    }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.appendChild(helper);
    helper.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (err) {
      ok = false;
    }
    document.body.removeChild(helper);
    return ok;
  }

  function flashButton(button, text) {
    const original = button.dataset.label || button.textContent;
    button.dataset.label = original;
    button.textContent = text;
    window.setTimeout(() => {
      button.textContent = original;
    }, 1200);
  }

  /* ---------- Navigator: pages, menu, target ---------- */

  function showPage(name) {
    const page = name === "keys" ? "keys" : "dashboard";
    $("#page-dashboard").hidden = page !== "dashboard";
    $("#page-keys").hidden = page !== "keys";
    $$(".nav-link").forEach((btn) => btn.classList.toggle("active", btn.dataset.page === page));
    closeMenu();
    if (page === "dashboard") {
      resizeCanvas();
      drawChart();
    }
  }

  function closeMenu() {
    $("#nav").classList.remove("open");
    $("#hamburger").setAttribute("aria-expanded", "false");
  }

  /* ---------- Keyboard shortcuts & help dialog ---------- */

  function isEditableTarget(target) {
    if (!target || typeof target !== "object") return false;
    const tag = target.tagName ? target.tagName.toUpperCase() : "";
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return true;
    return Boolean(target.isContentEditable);
  }

  function isShortcutsOpen() {
    const dialog = $("#shortcuts-dialog");
    return Boolean(dialog && !dialog.hidden);
  }

  function openShortcutsDialog() {
    const dialog = $("#shortcuts-dialog");
    const button = $("#shortcuts-btn");
    if (!dialog) return;
    closeMenu();
    dialog.hidden = false;
    if (button) button.setAttribute("aria-expanded", "true");
    const closeBtn = $("#shortcuts-close");
    if (closeBtn) closeBtn.focus();
  }

  function closeShortcutsDialog() {
    const dialog = $("#shortcuts-dialog");
    const button = $("#shortcuts-btn");
    if (!dialog || dialog.hidden) return;
    const restoreFocus = dialog.contains(document.activeElement);
    dialog.hidden = true;
    if (button) {
      button.setAttribute("aria-expanded", "false");
      if (restoreFocus) button.focus();
    }
  }

  function toggleShortcutsDialog() {
    if (isShortcutsOpen()) closeShortcutsDialog();
    else openShortcutsDialog();
  }

  function handleShortcutKeydown(event) {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    if (isEditableTarget(event.target)) return;

    const key = event.key;
    if (key === "Escape") {
      if (isShortcutsOpen() || $("#nav").classList.contains("open")) {
        event.preventDefault();
        closeShortcutsDialog();
        closeMenu();
      }
      return;
    }
    if (key === "?") {
      event.preventDefault();
      toggleShortcutsDialog();
      return;
    }
    if (/^[1-5]$/.test(key)) {
      const scene = SCENES[Number(key) - 1];
      if (!scene) return;
      event.preventDefault();
      state.scene = scene.id;
      saveState();
      renderDashboard();
      return;
    }
    const lower = key.toLowerCase();
    if (lower === "m") {
      event.preventDefault();
      state.ingests[0].muted = !state.ingests[0].muted;
      saveState();
      renderDashboard();
    } else if (lower === "g") {
      event.preventDefault();
      showPage("dashboard");
    } else if (lower === "k") {
      event.preventDefault();
      showPage("keys");
    }
  }

  /* ---------- Bitrate chart ---------- */

  const canvas = $("#bitrate-chart");
  const ctx = canvas.getContext("2d");
  const CHART_HEIGHT = 220;

  function resizeCanvas() {
    if (!canvas || !ctx) return;
    const dpr = window.devicePixelRatio || 1;
    const width = Math.max(260, Math.round(canvas.clientWidth || 560));
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(CHART_HEIGHT * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function roundRect(context, x, y, w, h, r) {
    const radius = Math.min(r, w / 2, h / 2);
    context.beginPath();
    context.moveTo(x + radius, y);
    context.arcTo(x + w, y, x + w, y + h, radius);
    context.arcTo(x + w, y + h, x, y + h, radius);
    context.arcTo(x, y + h, x, y, radius);
    context.arcTo(x, y, x + w, y, radius);
    context.closePath();
  }

  function drawChart() {
    if (!ctx) return;
    const width = Math.max(260, Math.round(canvas.clientWidth || 560));
    const height = CHART_HEIGHT;
    ctx.clearRect(0, 0, width, height);

    const left = 46;
    const right = 14;
    const top = 18;
    const bottom = 22;
    const plotW = width - left - right;
    const plotH = height - top - bottom;

    const peak = Math.max(...samples, 0);
    const yMax = Math.max(1600, Math.ceil((peak + 1) / 400) * 400);
    const yFor = (value) => top + plotH - (Math.max(0, value) / yMax) * plotH;

    /* vertical grid */
    ctx.strokeStyle = "rgba(25, 30, 35, 0.22)";
    ctx.lineWidth = 1;
    for (let i = 0; i <= 12; i += 1) {
      const x = Math.round(left + (plotW * i) / 12) + 0.5;
      ctx.beginPath();
      ctx.moveTo(x, top);
      ctx.lineTo(x, top + plotH);
      ctx.stroke();
    }

    /* horizontal grid + labels */
    ctx.fillStyle = "#1c2126";
    ctx.font = "600 11px system-ui, -apple-system, 'Segoe UI', Arial, sans-serif";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let value = 0; value <= yMax; value += 400) {
      const y = Math.round(yFor(value)) + 0.5;
      ctx.strokeStyle = "rgba(25, 30, 35, 0.3)";
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(left + plotW, y);
      ctx.stroke();
      ctx.fillText(value.toLocaleString("en-US"), left - 8, y);
    }

    /* threshold lines with labels */
    const drawThreshold = (value, color, label, labelX) => {
      if (value > yMax) return;
      const y = Math.round(yFor(value)) + 0.5;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(left, y);
      ctx.lineTo(left + plotW, y);
      ctx.stroke();
      ctx.font = "700 11px system-ui, -apple-system, 'Segoe UI', Arial, sans-serif";
      const textW = ctx.measureText(label).width;
      const pillW = textW + 14;
      const pillH = 16;
      const px = left + plotW * labelX - pillW / 2;
      const py = y - pillH - 3;
      roundRect(ctx, px, py, pillW, pillH, 3);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.fillStyle = color === "#f2b200" ? "#2a2100" : "#ffffff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(label, px + pillW / 2, py + pillH / 2 + 0.5);
    };
    drawThreshold(1500, "#f2b200", "Low-bitrate", 0.6);
    drawThreshold(300, "#e0243a", "Offline", 0.5);

    /* data line and sample dots */
    const step = plotW / (SAMPLE_COUNT - 1);
    ctx.strokeStyle = "#eef3f8";
    ctx.lineWidth = 2.5;
    ctx.lineJoin = "round";
    ctx.beginPath();
    samples.forEach((value, i) => {
      const x = left + i * step;
      const y = yFor(value);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();

    samples.forEach((value, i) => {
      const x = left + i * step;
      const y = yFor(value);
      ctx.beginPath();
      ctx.arc(x, y, 2.6, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = "#2b3036";
      ctx.lineWidth = 1.3;
      ctx.stroke();
    });
  }

  function sampleOnce() {
    tick += 1;
    let total = 0;
    state.ingests.forEach((ing, i) => {
      if (state.streamLive && ing.live && !ing.muted) {
        const wobble = 90 * Math.sin(tick / 3.1 + i * 1.7) + 45 * Math.sin(tick / 1.3 + i);
        total += Math.max(0, Math.round(INGEST_TARGETS[i] + wobble));
      }
    });
    samples.push(total);
    samples.shift();
    drawChart();
  }

  /* ---------- Events ---------- */

  $("#ingest-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-act]");
    if (!button) return;
    const row = button.closest(".ingest");
    const ing = state.ingests[Number(row.dataset.i)];
    const act = button.dataset.act;
    if (act === "mute") ing.muted = true;
    else if (act === "unmute") ing.muted = false;
    else if (act === "fix") ing.live = true;
    saveState();
    renderDashboard();
  });

  $("#scene-list").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-scene]");
    if (!button) return;
    state.scene = button.dataset.scene;
    saveState();
    renderDashboard();
  });

  $("#btn-start").addEventListener("click", () => {
    state.streamLive = true;
    saveState();
    sampleOnce();
    renderDashboard();
  });

  $("#btn-stop").addEventListener("click", () => {
    state.streamLive = false;
    saveState();
    sampleOnce();
    renderDashboard();
  });

  $("#target-select").addEventListener("change", (event) => {
    state.target = event.target.value;
    saveState();
    renderStatus();
  });

  $("#keys-list").addEventListener("input", (event) => {
    const input = event.target.closest(".key-input");
    if (!input) return;
    const row = input.closest(".key-row");
    state.keys[Number(row.dataset.i)].value = input.value;
    saveState();
  });

  $("#keys-list").addEventListener("change", (event) => {
    const select = event.target.closest("select[data-proto]");
    if (!select) return;
    const i = Number(select.dataset.proto);
    state.keys[i].proto = select.value;
    const input = $(`#key-${i}`);
    if (input) input.placeholder = `Paste full ${select.value} ingest URL`;
    saveState();
  });

  $("#keys-list").addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-key-act]");
    if (!button) return;
    const i = Number(button.dataset.i);
    const input = $(`#key-${i}`);
    if (button.dataset.keyAct === "copy") {
      const ok = await copyText(state.keys[i].value);
      flashButton(button, ok ? "Copied!" : "Empty/denied");
    } else {
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      button.textContent = showing ? "Show" : "Hide";
      button.setAttribute("aria-pressed", String(!showing));
    }
  });

  $$("[data-page]").forEach((el) => {
    el.addEventListener("click", () => showPage(el.dataset.page));
  });

  $("#hamburger").addEventListener("click", () => {
    const nav = $("#nav");
    const open = nav.classList.toggle("open");
    $("#hamburger").setAttribute("aria-expanded", String(open));
  });

  $("#shortcuts-btn").addEventListener("click", toggleShortcutsDialog);
  $("#shortcuts-close").addEventListener("click", closeShortcutsDialog);
  $("#shortcuts-dialog").addEventListener("click", (event) => {
    if (event.target === event.currentTarget) closeShortcutsDialog();
  });
  document.addEventListener("keydown", handleShortcutKeydown);

  $("#shutdown-btn").addEventListener("click", async () => {
    const button = $("#shutdown-btn");
    if (!window.confirm("Stop the local streamkit dashboard server?")) return;
    button.disabled = true;
    try {
      await fetch("/api/shutdown", { method: "POST", headers: { "X-Streamkit-Action": "shutdown" } });
      document.body.innerHTML =
        '<div style="margin:auto;padding:40px;text-align:center;color:#e8edf2;font-family:system-ui,sans-serif">' +
        "<h1>streamkit server stopped</h1><p>You can close this tab.</p></div>";
    } catch (err) {
      button.disabled = false;
      button.textContent = "Shutdown failed";
    }
  });

  window.addEventListener("resize", () => {
    resizeCanvas();
    drawChart();
  });

  /* ---------- Backend status (real local API) ---------- */

  async function refreshBackendStatus() {
    const el = $("#api-status");
    if (!el) return;
    el.className = "api-status";
    el.textContent = "API: checking…";
    try {
      const [healthRes, serversRes] = await Promise.all([
        fetch("/api/health", { headers: { "Accept": "application/json" } }),
        fetch("/api/servers", { headers: { "Accept": "application/json" } }),
      ]);
      if (!healthRes.ok || !serversRes.ok) {
        const status = healthRes.ok ? serversRes.status : healthRes.status;
        const err = new Error("HTTP " + status);
        err.status = status;
        throw err;
      }
      const health = await healthRes.json();
      const servers = await serversRes.json();
      const count = Array.isArray(servers.servers) ? servers.servers.length : 0;
      const version = health && health.version ? String(health.version) : "unknown";
      el.classList.add("ok");
      el.textContent = "API: connected · v" + version + " · " + count + " server" + (count === 1 ? "" : "s");
      el.title = "Local backend connected (real /api/health response)";
    } catch (err) {
      el.classList.add("err");
      if (location.protocol === "file:") {
        el.textContent = "API: unavailable (open via streamkit dashboard)";
        el.title = "Open this page via `python -m streamkit dashboard` to use local API endpoints.";
      } else if (err && err.status === 404) {
        el.textContent = "API: not available";
        el.title = "Local dashboard is running, but /api/health is not available in this build.";
      } else {
        el.textContent = "API: disconnected";
        el.title = "Could not reach local API endpoints.";
      }
    }
  }

  /* ---------- Boot ---------- */

  $("#target-select").value = state.target;
  renderKeys();
  renderDashboard();
  resizeCanvas();
  drawChart();
  window.setInterval(sampleOnce, 1000);
  refreshBackendStatus();
  window.setInterval(refreshBackendStatus, 15000);
})();
