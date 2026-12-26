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

  /* ---------- Setup wizard page ---------- */

  const SETUP_STEP_KEYS = ["deployment", "source", "ingest", "obs", "automation", "verify"];
  const SETUP_TAB_LABELS = ["Deployment", "Source", "Ingest", "OBS", "Automation", "Verify"];
  const setupState = { loaded: false, payload: null, step: 0, scenes: [], verification: null, busy: false };
  let setupStatusTimer = 0;

  function setupShowError(message) {
    const el = $("#setup-error");
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = message;
  }

  function setupShowStatus(message) {
    const el = $("#setup-status");
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      return;
    }
    el.hidden = false;
    el.textContent = message;
    window.clearTimeout(setupStatusTimer);
    setupStatusTimer = window.setTimeout(() => {
      el.hidden = true;
      el.textContent = "";
    }, 5000);
  }

  async function setupRequest(url, options = {}) {
    const method = options.method || "GET";
    const headers = { Accept: "application/json" };
    const opts = { method, headers };
    if (options.body !== null && options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(options.body);
    }
    if (method !== "GET") headers["X-Streamkit-Action"] = "setup:write";
    let res;
    try {
      res = await fetch(url, opts);
    } catch (err) {
      throw new Error("Cannot reach the local StreamKit API. Start it with: python -m streamkit dashboard");
    }
    let data = null;
    try {
      data = await res.json();
    } catch (err) {
      data = null;
    }
    if (!res.ok) {
      const error = new Error(data && data.error ? String(data.error) : "Request failed (HTTP " + res.status + ")");
      error.status = res.status;
      throw error;
    }
    return data || {};
  }

  function randomSetupKey(prefix) {
    const bytes = new Uint8Array(8);
    if (window.crypto && window.crypto.getRandomValues) {
      window.crypto.getRandomValues(bytes);
    } else {
      for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
    }
    const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    return prefix + "-" + hex;
  }

  function setupHostPort(host, port) {
    const clean = String(host || "").trim();
    if (clean.includes(":") && !clean.startsWith("[")) return "[" + clean + "]:" + port;
    return clean + ":" + port;
  }

  function setupNumber(selector, label, opts = {}) {
    const input = $(selector);
    const raw = input ? input.value.trim() : "";
    if (raw === "") throw new Error(label + " is required.");
    const value = Number(raw);
    if (!Number.isFinite(value) || (opts.integer && !Number.isInteger(value))) {
      throw new Error(label + " must be " + (opts.integer ? "a whole number." : "a number."));
    }
    if (opts.min !== undefined && value < opts.min) throw new Error(label + " must be at least " + opts.min + ".");
    if (opts.positive && value <= 0) throw new Error(label + " must be greater than 0.");
    return value;
  }

  function renderSetupOptions() {
    if (!setupState.payload) return;
    const config = setupState.payload.config;
    const options = setupState.payload.options || {};
    $("#setup-deployments").innerHTML = (options.deployments || [])
      .map(
        (item) => `
          <label class="setup-option">
            <input type="radio" name="setup-deployment" value="${escapeHtml(item.key)}"${item.key === config.deployment ? " checked" : ""}>
            <span>
              <span class="setup-option-title">${escapeHtml(item.label)}</span>
              <span class="setup-option-desc">${escapeHtml(item.description)}</span>
              <span class="setup-option-guide">Guide: ${escapeHtml(item.guide || "")}</span>
            </span>
          </label>`
      )
      .join("");
    $("#setup-sources").innerHTML = (options.sources || [])
      .map(
        (item) => `
          <label class="setup-option">
            <input type="radio" name="setup-source" value="${escapeHtml(item.key)}"${item.key === config.source ? " checked" : ""}>
            <span>
              <span class="setup-option-title">${escapeHtml(item.label)}</span>
              <span class="setup-option-desc">${escapeHtml(item.description)}</span>
              <span class="setup-option-guide">Guide: ${escapeHtml(item.guide || "")}</span>
            </span>
          </label>`
      )
      .join("");
  }

  function renderSetupProgress() {
    if (!setupState.payload) return;
    const progress = setupState.payload.progress;
    $("#setup-progress-text").textContent =
      progress.completed + " of " + progress.total + " steps complete" + (setupState.payload.config.verified_at ? " · verified" : "");
    $("#setup-progress-bar").style.width = progress.percent + "%";
  }

  function renderSetupTabs() {
    if (!setupState.payload) return;
    const steps = setupState.payload.progress.steps || [];
    $("#setup-tabs").innerHTML = steps
      .map((step, i) => {
        const active = i === setupState.step;
        const label = SETUP_TAB_LABELS[i] || step.title;
        return `<button type="button" role="tab" aria-selected="${active}" class="setup-tab${active ? " active" : ""}${step.complete ? " done" : ""}" data-setup-step="${i}" title="${escapeHtml(step.title)}"><span class="setup-tab-dot"></span>${i + 1}. ${escapeHtml(label)}</button>`;
      })
      .join("");
  }

  function renderSetupPanel() {
    $$("[data-setup-panel]").forEach((panel) => {
      panel.hidden = Number(panel.dataset.setupPanel) !== setupState.step;
    });
    $("#setup-back").hidden = setupState.step === 0;
    const next = $("#setup-next");
    next.hidden = setupState.step === 5;
    next.textContent = setupState.step === 4 ? "Save & go to verify" : "Save & next";
  }

  function renderSetupDatalist() {
    $("#setup-scene-options").innerHTML = setupState.scenes
      .map((scene) => `<option value="${escapeHtml(scene)}"></option>`)
      .join("");
  }

  function refreshSetupSecretHints() {
    if (!setupState.payload) return;
    const c = setupState.payload.config;
    const keyInput = $("#setup-stream-key");
    keyInput.placeholder = c.stream_key_configured
      ? "Saved: " + c.stream_key_masked + " (leave blank to keep)"
      : "Enter a stream key (leave blank for default)";
    $("#setup-stream-key-note").textContent = c.stream_key_configured
      ? "Saved key: " + c.stream_key_masked + ". Enter a new value only to replace it."
      : "No key saved yet. Leave blank to use the default path name 'main'.";
    $("#setup-backup-key").placeholder = c.backup_stream_key_masked
      ? "Saved: " + c.backup_stream_key_masked + " (leave blank to keep)"
      : "Backup stream key (leave blank to generate)";
    $("#setup-obs-password").placeholder = c.obs_password_configured
      ? "Saved password is set (leave blank to keep)"
      : "No password saved";
  }

  function fillSetupForms() {
    if (!setupState.payload) return;
    const c = setupState.payload.config;
    $("#setup-advertise-host").value = c.advertise_host;
    $("#setup-protocol").value = c.preferred_protocol;
    $("#setup-rtmp-port").value = c.rtmp_port;
    $("#setup-srt-port").value = c.srt_port;
    $("#setup-srt-latency").value = c.srt_min_latency_ms;
    $("#setup-stream-key").value = "";
    $("#setup-backup-enabled").checked = Boolean(c.backup_stream_key_masked);
    $("#setup-backup-key").value = "";
    $("#setup-obs-host").value = c.obs_host;
    $("#setup-obs-port").value = c.obs_port;
    $("#setup-obs-tls").checked = Boolean(c.obs_tls);
    $("#setup-obs-password").value = "";
    $("#setup-live-scene").value = c.live_scene;
    $("#setup-brb-scene").value = c.brb_scene;
    $("#setup-connection-lost-scene").value = c.connection_lost_scene;
    $("#setup-reconnecting-scene").value = c.reconnecting_scene;
    $("#setup-low-bitrate").value = c.low_bitrate_kbps;
    $("#setup-recovery-delay").value = c.recovery_delay_s;
    refreshSetupSecretHints();
  }

  function readSetupDraft() {
    const c = setupState.payload.config;
    const dep = document.querySelector('input[name="setup-deployment"]:checked');
    const src = document.querySelector('input[name="setup-source"]:checked');
    return {
      deployment: dep ? dep.value : c.deployment,
      source: src ? src.value : c.source,
      protocol: $("#setup-protocol").value,
      advertiseHost: $("#setup-advertise-host").value.trim(),
      streamKey: $("#setup-stream-key").value.trim(),
      backupEnabled: $("#setup-backup-enabled").checked,
      backupKey: $("#setup-backup-key").value.trim(),
      obsHost: $("#setup-obs-host").value.trim(),
      obsPort: $("#setup-obs-port").value.trim(),
      obsTls: $("#setup-obs-tls").checked,
      obsPassword: $("#setup-obs-password").value,
      liveScene: $("#setup-live-scene").value.trim(),
      brbScene: $("#setup-brb-scene").value.trim(),
      connectionLostScene: $("#setup-connection-lost-scene").value.trim(),
      reconnectingScene: $("#setup-reconnecting-scene").value.trim(),
    };
  }

  function setupIngestPayload(draft, c) {
    const payload = {
      preferred_protocol: draft.protocol,
      advertise_host: draft.advertiseHost,
      rtmp_port: setupNumber("#setup-rtmp-port", "RTMP port", { integer: true, min: 1 }),
      srt_port: setupNumber("#setup-srt-port", "SRT port", { integer: true, min: 1 }),
      srt_min_latency_ms: setupNumber("#setup-srt-latency", "SRT latency", { integer: true, min: 1 }),
    };
    if (draft.streamKey) payload.stream_key = draft.streamKey;
    if (!draft.backupEnabled) {
      payload.backup_stream_key = null;
    } else if (draft.backupKey) {
      payload.backup_stream_key = draft.backupKey;
    } else if (!c.backup_stream_key_masked) {
      payload.backup_stream_key = randomSetupKey("backup");
    }
    return payload;
  }

  function setupCompletedWith(stepKey) {
    const completed = new Set(setupState.payload.config.completed_steps || []);
    if (stepKey) completed.add(stepKey);
    return Array.from(completed);
  }

  function buildAllSetupPayload() {
    const c = setupState.payload.config;
    const draft = readSetupDraft();
    const payload = {
      deployment: draft.deployment,
      source: draft.source,
      ...setupIngestPayload(draft, c),
      obs_host: draft.obsHost,
      obs_port: setupNumber("#setup-obs-port", "OBS port", { integer: true, min: 1 }),
      obs_tls: draft.obsTls,
      live_scene: draft.liveScene,
      brb_scene: draft.brbScene,
      connection_lost_scene: draft.connectionLostScene,
      reconnecting_scene: draft.reconnectingScene,
      low_bitrate_kbps: setupNumber("#setup-low-bitrate", "Low bitrate threshold", { positive: true }),
      recovery_delay_s: setupNumber("#setup-recovery-delay", "Recovery delay", { min: 0 }),
    };
    if (draft.obsPassword) payload.obs_password = draft.obsPassword;
    const completed = new Set(c.completed_steps || []);
    SETUP_STEP_KEYS.slice(0, 5).forEach((key) => completed.add(key));
    payload.completed_steps = Array.from(completed);
    return payload;
  }

  function buildStepSetupPayload(stepIndex) {
    if (stepIndex === 5) return buildAllSetupPayload();
    const c = setupState.payload.config;
    const draft = readSetupDraft();
    const stepKey = SETUP_STEP_KEYS[stepIndex];
    const completed = setupCompletedWith(stepKey);
    if (stepKey === "deployment") return { deployment: draft.deployment, completed_steps: completed };
    if (stepKey === "source") {
      return { source: draft.source, preferred_protocol: draft.protocol, completed_steps: completed };
    }
    if (stepKey === "ingest") return { ...setupIngestPayload(draft, c), completed_steps: completed };
    if (stepKey === "obs") {
      const payload = {
        obs_host: draft.obsHost,
        obs_port: setupNumber("#setup-obs-port", "OBS port", { integer: true, min: 1 }),
        obs_tls: draft.obsTls,
        completed_steps: completed,
      };
      if (draft.obsPassword) payload.obs_password = draft.obsPassword;
      return payload;
    }
    return {
      live_scene: draft.liveScene,
      brb_scene: draft.brbScene,
      connection_lost_scene: draft.connectionLostScene,
      reconnecting_scene: draft.reconnectingScene,
      low_bitrate_kbps: setupNumber("#setup-low-bitrate", "Low bitrate threshold", { positive: true }),
      recovery_delay_s: setupNumber("#setup-recovery-delay", "Recovery delay", { min: 0 }),
      completed_steps: completed,
    };
  }

  async function saveSetupPayload(payload, successMessage) {
    if (setupState.busy) return null;
    setupState.busy = true;
    setupShowError("");
    try {
      const data = await setupRequest("/api/setup", { method: "POST", body: payload });
      setupState.payload = data;
      setupState.revealed = null;
      $("#setup-stream-key").value = "";
      $("#setup-backup-key").value = "";
      $("#setup-obs-password").value = "";
      renderSetupAll();
      if (successMessage) setupShowStatus(successMessage);
      return data;
    } catch (err) {
      setupShowError(err.message);
      return null;
    } finally {
      setupState.busy = false;
    }
  }

  function renderSetupEndpoints() {
    if (!setupState.payload) return;
    const c = setupState.payload.config;
    const draft = readSetupDraft();
    const host = draft.advertiseHost || c.advertise_host;
    const rtmpPort = Number($("#setup-rtmp-port").value) || c.rtmp_port;
    const srtPort = Number($("#setup-srt-port").value) || c.srt_port;
    const latency = Number($("#setup-srt-latency").value) || c.srt_min_latency_ms;
    const keyShown = c.stream_key_masked || "****";
    const backupShown = c.backup_stream_key_masked || "****";
    const rows = [
      { key: "rtmp", label: "RTMP URL", value: "rtmp://" + setupHostPort(host, rtmpPort) + "/" + keyShown, secret: true },
      {
        key: "srt",
        label: "SRT URL",
        value: "srt://" + setupHostPort(host, srtPort) + "?streamid=publish:" + keyShown + "&latency=" + latency,
        secret: true,
      },
      { key: "obs-server", label: "OBS server", value: "rtmp://" + setupHostPort(host, rtmpPort) + "/", secret: false },
      { key: "obs-key", label: "OBS stream key", value: keyShown, secret: true },
    ];
    if (draft.backupEnabled) {
      rows.push(
        { key: "backup-rtmp", label: "Backup RTMP URL", value: "rtmp://" + setupHostPort(host, rtmpPort) + "/" + backupShown, secret: true },
        {
          key: "backup-srt",
          label: "Backup SRT URL",
          value: "srt://" + setupHostPort(host, srtPort) + "?streamid=publish:" + backupShown + "&latency=" + latency,
          secret: true,
        },
        { key: "backup-obs-key", label: "Backup stream key", value: backupShown, secret: true }
      );
    }
    $("#setup-endpoints").innerHTML = rows
      .map(
        (row) => `
          <div class="setup-endpoint">
            <span class="setup-endpoint-label">${escapeHtml(row.label)}</span>
            <code data-endpoint-value="${row.key}" data-masked="${escapeHtml(row.value)}">${escapeHtml(row.value)}</code>
            <span class="setup-endpoint-actions">
              <button class="btn-mini" type="button" data-endpoint-copy="${row.key}">Copy</button>
              ${row.secret ? `<button class="btn-mini" type="button" data-endpoint-show="${row.key}" aria-pressed="false">Show</button>` : ""}
            </span>
          </div>`
      )
      .join("");
    const notes = setupState.payload.deployment_instructions || [];
    $("#setup-deployment-notes").innerHTML = notes.length
      ? notes.map((note) => `<li>${escapeHtml(note)}</li>`).join("")
      : "<li>Run verification for deployment-specific notes.</li>";
  }

  function renderSetupAll() {
    if (!setupState.payload) return;
    renderSetupOptions();
    renderSetupProgress();
    renderSetupTabs();
    renderSetupPanel();
    refreshSetupSecretHints();
    renderSetupEndpoints();
  }

  function goToSetupStep(index) {
    setupState.step = Math.max(0, Math.min(5, index));
    setupShowError("");
    renderSetupTabs();
    renderSetupPanel();
  }

  async function loadSetup() {
    try {
      const data = await setupRequest("/api/setup");
      setupState.payload = data;
      setupState.loaded = true;
      setupState.scenes = [];
      fillSetupForms();
      const steps = data.progress.steps || [];
      const nextIncomplete = steps.findIndex((step) => !step.complete);
      setupState.step = nextIncomplete >= 0 ? nextIncomplete : 5;
      renderSetupAll();
      renderSetupDatalist();
    } catch (err) {
      $("#setup-progress-text").textContent = "Unavailable";
      setupShowError("Could not load setup: " + err.message);
    }
  }

  async function setupNext() {
    let payload;
    try {
      payload = buildStepSetupPayload(setupState.step);
    } catch (err) {
      setupShowError(err.message);
      return;
    }
    const saved = await saveSetupPayload(payload, "Progress saved.");
    if (!saved) return;
    if (setupState.step < 5) goToSetupStep(setupState.step + 1);
  }

  async function revealSetupEndpoints() {
    if (!setupState.revealed || !setupState.revealed.endpoints) {
      let payload;
      try {
        payload = buildStepSetupPayload(2);
      } catch (err) {
        setupShowError(err.message);
        return null;
      }
      const saved = await saveSetupPayload(payload, null);
      if (!saved) return null;
      try {
        const data = await setupRequest("/api/setup/reveal", { method: "POST", body: { field: "ingest" } });
        setupState.revealed = { endpoints: data.endpoints || {} };
      } catch (err) {
        setupShowError(err.message);
        return null;
      }
    }
    return setupState.revealed.endpoints;
  }

  function revealedEndpointValue(endpoints, epKey) {
    if (!endpoints) return "";
    const isBackup = epKey.startsWith("backup-");
    const item = isBackup ? endpoints.backup : endpoints.primary;
    const kind = isBackup ? epKey.slice(7) : epKey;
    if (!item) return "";
    if (kind === "rtmp") return item.rtmp_url || "";
    if (kind === "srt") return item.srt_url || "";
    if (kind === "obs-server") return item.obs_rtmp_server || "";
    if (kind === "obs-key") return item.obs_stream_key || "";
    return "";
  }

  function obsTroubleshootingHints(code) {
    if (code === "auth_required" || code === "auth_failed") {
      return ["Open OBS -> Tools -> WebSocket Server Settings and check the password.", "Enter the same password in StreamKit and test again."];
    }
    if (code === "connection_refused") {
      return ["Start OBS and enable Tools -> WebSocket Server Settings -> Enable WebSocket server.", "Check the OBS host and port (default 4455)."];
    }
    if (code === "timeout") return ["Check that OBS is running and not blocked by a firewall or VPN.", "Confirm OBS listens on the selected WebSocket port."];
    if (code === "host_not_found") return ["Check the OBS host name or IP address. Use 127.0.0.1 when OBS runs on this computer."];
    if (code === "tls_error") return ["Use ws:// unless OBS uses a trusted TLS certificate."];
    return ["Open OBS -> Tools -> WebSocket Server Settings and enable the WebSocket server, then test again."];
  }

  function renderObsResult(result) {
    const el = $("#setup-obs-result");
    el.hidden = false;
    if (result && result.ok) {
      setupState.scenes = Array.isArray(result.scenes) ? result.scenes.slice() : [];
      renderSetupDatalist();
      const chips = setupState.scenes.length
        ? `<div class="setup-scenes">${setupState.scenes.map((scene) => `<span class="setup-scene-chip">${escapeHtml(scene)}</span>`).join("")}</div>`
        : '<p class="setup-hint">OBS reported no scenes.</p>';
      el.innerHTML = `
        <h4>OBS connection OK</h4>
        <div class="setup-check-detail">obs-websocket ${escapeHtml(result.obs_websocket_version || "version unknown")}${result.current_scene ? " · current program scene: " + escapeHtml(result.current_scene) : ""}</div>
        <div class="setup-subhead"><strong>Scenes discovered</strong> <span class="setup-hint">Scene names are available as suggestions in step 5.</span></div>
        ${chips}`;
      return;
    }
    const code = result && result.error_code ? result.error_code : "";
    const hints = obsTroubleshootingHints(code);
    el.innerHTML = `
      <h4>OBS connection failed</h4>
      <div class="setup-check-detail">${escapeHtml((result && result.error) || "Could not connect to OBS.")}</div>
      <ul class="setup-troubleshoot">${hints.map((hint) => `<li>${escapeHtml(hint)}</li>`).join("")}</ul>`;
  }

  async function testObsConnection() {
    const button = $("#setup-obs-test");
    let payload;
    try {
      const host = $("#setup-obs-host").value.trim();
      if (!host) throw new Error("Enter the OBS WebSocket host (use 127.0.0.1 when OBS runs on this computer).");
      payload = {
        host,
        port: setupNumber("#setup-obs-port", "OBS port", { integer: true, min: 1 }),
        tls: $("#setup-obs-tls").checked,
      };
      const password = $("#setup-obs-password").value;
      if (password) payload.password = password;
    } catch (err) {
      renderObsResult({ ok: false, error: err.message, error_code: "" });
      return;
    }
    setupShowError("");
    button.disabled = true;
    button.textContent = "Testing OBS…";
    try {
      const result = await setupRequest("/api/setup/obs/test", { method: "POST", body: payload });
      renderObsResult(result);
    } catch (err) {
      renderObsResult({ ok: false, error: err.message, error_code: "" });
    } finally {
      button.disabled = false;
      button.textContent = "Test OBS connection & discover scenes";
    }
  }

  function renderSetupVerification(report) {
    const el = $("#setup-verify-result");
    el.hidden = false;
    const statusText =
      report.status === "ok"
        ? "All checks passed. Setup verified."
        : report.status === "partial"
        ? "Some checks could not be completed. Review the details below."
        : "Some checks failed. Use the troubleshooting steps below.";
    const checkItems = (report.checks || [])
      .map((check) => {
        const state = String(check.status || "skipped");
        return `
          <li class="check-${escapeHtml(state)}">
            <div class="setup-check-title">${escapeHtml(check.label || check.key)} <span class="setup-check-state">${escapeHtml(state)}</span></div>
            <div class="setup-check-detail">${escapeHtml(check.detail || "")}</div>
          </li>`;
      })
      .join("");
    const troubleshooting = (report.troubleshooting || [])
      .map(
        (item) => `
          <div class="setup-subhead"><strong>Fix: ${escapeHtml(item.check)}</strong></div>
          <div class="setup-check-detail">${escapeHtml(item.problem || "")}</div>
          <ul class="setup-troubleshoot">${(item.suggestions || []).map((suggestion) => `<li>${escapeHtml(suggestion)}</li>`).join("")}</ul>`
      )
      .join("");
    el.innerHTML = `<h4>${escapeHtml(statusText)}</h4><ul class="setup-checks">${checkItems}</ul>${troubleshooting}`;
    const testList = $("#setup-test-stream");
    const testSteps = report.test_stream || [];
    testList.innerHTML = testSteps.length
      ? testSteps.map((step) => `<li>${escapeHtml(step)}</li>`).join("")
      : "<li>No test stream steps available.</li>";
  }

  async function runSetupVerify() {
    const button = $("#setup-verify-btn");
    let payload;
    try {
      payload = buildAllSetupPayload();
    } catch (err) {
      setupShowError(err.message);
      return;
    }
    const saved = await saveSetupPayload(payload, null);
    if (!saved) return;
    setupShowError("");
    button.disabled = true;
    button.textContent = "Running checks…";
    try {
      const data = await setupRequest("/api/setup/verify", { method: "POST" });
      setupState.payload = data.setup;
      setupState.verification = data.verification;
      renderSetupAll();
      renderSetupVerification(data.verification);
      if (data.verification.status === "ok") setupShowStatus("All checks passed. Setup verified.");
      else if (data.verification.status === "partial") setupShowStatus("Verification finished. Some checks were skipped or need a live stream.");
      else setupShowStatus("Verification finished. Fix the failed checks and run it again.");
    } catch (err) {
      setupShowError(err.message);
    } finally {
      button.disabled = false;
      button.textContent = "Run setup verification";
    }
  }

  function downloadSetupText(filename, text, type) {
    const blob = new Blob([text], { type: type || "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function downloadSetupRelay() {
    try {
      const data = await setupRequest("/api/setup/relay", { method: "POST" });
      downloadSetupText(data.filename || "mediamtx.yml", data.yaml || "", "text/yaml");
      setupShowStatus("Downloaded " + (data.filename || "mediamtx.yml") + ". It contains stream keys; keep it private.");
    } catch (err) {
      setupShowError(err.message);
    }
  }

  async function downloadSetupDiagnostic() {
    try {
      const data = await setupRequest("/api/setup/diagnostic");
      downloadSetupText("streamkit-diagnostic.json", JSON.stringify(data, null, 2) + "\n");
      setupShowStatus("Downloaded diagnostic report with secrets removed.");
    } catch (err) {
      setupShowError(err.message);
    }
  }

  async function downloadSetupExport() {
    try {
      const data = await setupRequest("/api/setup/export");
      downloadSetupText("streamkit-setup-export.json", JSON.stringify(data, null, 2) + "\n");
      setupShowStatus("Downloaded safe setup export (no secrets).");
    } catch (err) {
      setupShowError(err.message);
    }
  }

  $("#setup-tabs").addEventListener("click", (event) => {
    const tab = event.target.closest("[data-setup-step]");
    if (tab) goToSetupStep(Number(tab.dataset.setupStep));
  });

  $("#setup-sources").addEventListener("change", (event) => {
    const input = event.target.closest('input[name="setup-source"]');
    if (!input || !setupState.payload) return;
    const source = (setupState.payload.options.sources || []).find((item) => item.key === input.value);
    if (source && source.default_protocol) $("#setup-protocol").value = source.default_protocol;
  });

  $("#page-setup").addEventListener("input", () => {
    if (setupState.payload) renderSetupEndpoints();
  });
  $("#setup-backup-enabled").addEventListener("change", () => {
    if (setupState.payload) renderSetupEndpoints();
  });

  $("#setup-endpoints").addEventListener("click", async (event) => {
    const copyButton = event.target.closest("[data-endpoint-copy]");
    const showButton = event.target.closest("[data-endpoint-show]");
    if (copyButton) {
      const epKey = copyButton.dataset.endpointCopy;
      const endpoints = await revealSetupEndpoints();
      if (!endpoints) return;
      const liveButton = $(`[data-endpoint-copy="${epKey}"]`) || copyButton;
      const ok = await copyText(revealedEndpointValue(endpoints, epKey));
      flashButton(liveButton, ok ? "Copied!" : "Copy failed");
      return;
    }
    if (showButton) {
      const epKey = showButton.dataset.endpointShow;
      if (showButton.getAttribute("aria-pressed") === "true") {
        const codeEl = $(`[data-endpoint-value="${epKey}"]`);
        if (codeEl) codeEl.textContent = codeEl.dataset.masked || "****";
        showButton.textContent = "Show";
        showButton.setAttribute("aria-pressed", "false");
        return;
      }
      const endpoints = await revealSetupEndpoints();
      if (!endpoints) return;
      const liveCode = $(`[data-endpoint-value="${epKey}"]`);
      const liveShow = $(`[data-endpoint-show="${epKey}"]`);
      if (!liveCode || !liveShow) return;
      liveCode.textContent = revealedEndpointValue(endpoints, epKey);
      liveShow.textContent = "Hide";
      liveShow.setAttribute("aria-pressed", "true");
    }
  });

  $("#setup-back").addEventListener("click", () => {
    if (setupState.step > 0) goToSetupStep(setupState.step - 1);
  });
  $("#setup-next").addEventListener("click", setupNext);
  $("#setup-obs-test").addEventListener("click", testObsConnection);
  $("#setup-verify-btn").addEventListener("click", runSetupVerify);
  $("#setup-save-btn").addEventListener("click", async () => {
    try {
      await saveSetupPayload(buildAllSetupPayload(), "Settings saved.");
    } catch (err) {
      setupShowError(err.message);
    }
  });
  $("#setup-download-relay").addEventListener("click", downloadSetupRelay);
  $("#setup-download-diagnostic").addEventListener("click", downloadSetupDiagnostic);
  $("#setup-download-export").addEventListener("click", downloadSetupExport);

  /* ---------- Navigator: pages, menu, target ---------- */

  function showPage(name) {
    const page = name === "keys" ? "keys" : name === "setup" ? "setup" : "dashboard";
    $("#page-dashboard").hidden = page !== "dashboard";
    $("#page-keys").hidden = page !== "keys";
    $("#page-setup").hidden = page !== "setup";
    $$(".nav-link").forEach((btn) => btn.classList.toggle("active", btn.dataset.page === page));
    closeMenu();
    if (page === "dashboard") {
      resizeCanvas();
      drawChart();
    }
    if (page === "setup" && !setupState.loaded) loadSetup();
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
  loadSetup();
})();
