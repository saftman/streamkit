(() => {
  "use strict";

  /* ---------- Utilities ---------- */
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const icon = (name, cls = "") => `<svg class="icon ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
  const esc = (value) =>
    String(value === null || value === undefined ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const badge = (text, tone = "neutral") => `<span class="badge badge-${tone}">${esc(text)}</span>`;
  const stateBox = (tone, iconName, title, text) =>
    `<div class="state-box${tone ? " is-" + tone : ""}">${icon(iconName)}<div><strong>${esc(title)}</strong>${text ? " " + esc(text) : ""}</div></div>`;
  const emptyState = (iconName, title, text) =>
    `<div class="empty-state">${icon(iconName)}<strong>${esc(title)}</strong><span>${esc(text)}</span></div>`;
  const field = (label, value, mono = false) =>
    `<div class="data-field"><dt>${esc(label)}</dt><dd${mono ? ' class="mono"' : ""}>${esc(value)}</dd></div>`;

  const fmtKbps = (value) => {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    return `${Math.round(value).toLocaleString("en-US")} kbps`;
  };
  const fmtNumber = (value, digits = 0) => {
    if (typeof value !== "number" || !Number.isFinite(value)) return "—";
    return value.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
  };
  const fmtDuration = (seconds) => {
    if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds < 0) return "—";
    const s = Math.floor(seconds);
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    if (m < 60) return `${m}m ${s % 60}s`;
    const h = Math.floor(m / 60);
    return `${h}h ${m % 60}m`;
  };
  const fmtTime = (ts) => {
    if (typeof ts !== "number" || !Number.isFinite(ts)) return "—";
    return new Date(ts * 1000).toLocaleTimeString([], { hour12: false, hour: "2-digit", minute: "2-digit", second: "2-digit" });
  };
  const fmtDateTime = (ts) => {
    if (typeof ts !== "number" || !Number.isFinite(ts)) return "—";
    return new Date(ts * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
  };
  const fmtRelative = (ts, nowMs = Date.now()) => {
    if (typeof ts !== "number" || !Number.isFinite(ts)) return "never";
    const diff = Math.max(0, nowMs / 1000 - ts);
    if (diff < 3) return "just now";
    if (diff < 60) return `${Math.round(diff)}s ago`;
    if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
    return `${Math.floor(diff / 3600)}h ago`;
  };
  const fmtBytes = (bytes) => {
    if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "—";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = bytes;
    let i = 0;
    while (value >= 1024 && i < units.length - 1) { value /= 1024; i += 1; }
    return `${value.toFixed(i === 0 ? 0 : value >= 10 ? 1 : 2)} ${units[i]}`;
  };
  const formatHostPort = (host, port) => {
    const clean = String(host || "").trim();
    if (!clean) return `:${port}`;
    if (clean.includes(":") && !clean.startsWith("[")) return `[${clean}]:${port}`;
    return `${clean}:${port}`;
  };
  const labelize = (key) => String(key || "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());

  const streamTone = (s) => (s === "live" ? "success" : s === "degraded" ? "warning" : s === "offline" ? "danger" : "muted");
  const streamBadgeTone = (s) => (s === "live" ? "success" : s === "degraded" ? "warning" : s === "offline" ? "danger" : "neutral");
  const qualityTone = (q) => (q === "stable" ? "success" : q === "low" ? "warning" : q === "offline" ? "danger" : q === "measuring" ? "accent" : "muted");
  const obsTone = (obs) => (obs.status === "connected" ? (obs.stale ? "warning" : "success") : obs.status === "failed" ? "danger" : "muted");
  const obsBadgeTone = (obs) => (obs.status === "connected" ? (obs.stale ? "warning" : "success") : obs.status === "failed" ? "danger" : "neutral");
  const autoBadgeTone = (auto) => (auto.status === "manual_brb" ? "warning" : auto.status === "manual_live" ? "success" : auto.status === "disabled" ? "neutral" : "accent");
  const autoTone = (auto) => (auto.status === "manual_brb" ? "warning" : auto.status === "manual_live" ? "success" : auto.status === "disabled" ? "muted" : "accent");
  const severityTone = (sev) => (sev === "critical" || sev === "error" ? "danger" : sev === "warning" ? "warning" : "accent");
  const deploymentLabel = (setup) => {
    const cfg = setup && setup.config;
    if (!setup || !cfg) return "Not configured";
    const dep = cfg.deployment || "local";
    const map = { local: "Local hosting", vps: "VPS relay", private_cloud: "Private cloud", hybrid: "Hybrid" };
    return map[dep] || labelize(dep);
  };

  /* ---------- Navigation metadata ---------- */
  const PAGES = {
    overview: { title: "Overview", kicker: "Operate" },
    live: { title: "Live Control", kicker: "Operate" },
    obs: { title: "OBS Control", kicker: "Operate" },
    automation: { title: "Scene Automation", kicker: "Operate" },
    network: { title: "Network Monitoring", kicker: "Monitor" },
    ingests: { title: "Ingest Servers", kicker: "Monitor" },
    keys: { title: "Stream Sources", kicker: "Monitor" },
    alerts: { title: "Alerts", kicker: "Monitor" },
    recordings: { title: "Recordings", kicker: "Library" },
    history: { title: "History", kicker: "Library" },
    overlays: { title: "Overlays", kicker: "Library" },
    plugins: { title: "Plugins", kicker: "Library" },
    deploy: { title: "Deployment", kicker: "System" },
    connect: { title: "Connect", kicker: "System" },
    diagnostics: { title: "Diagnostics", kicker: "System" },
    settings: { title: "Settings", kicker: "System" },
    setup: { title: "First-run setup", kicker: "Get started" },
  };

  /* ---------- Client state ---------- */
  const SESSION_TOKEN_KEY = "streamkit.auth.token";
  const OVERLAY_TOKEN_KEY = "streamkit.overlay.token";
  let authToken = "";
  try { authToken = window.sessionStorage.getItem(SESSION_TOKEN_KEY) || ""; } catch (err) { authToken = ""; }

  const app = {
    state: null,
    page: "overview",
    commandBusy: false,
    obsBusy: false,
    alertBusy: false,
    alertFilter: "all",
    alertSnapshotPending: false,
    alertSnapshotError: false,
    alertSnapshotRequest: 0,
    alertMarkup: null,
    pendingKinds: new Set(),
    bitrateHistory: [],
    lastSampleKey: "",
    interruptions: [],
    occurred: null,
    revealedEndpoints: null,
    revealedVisible: new Set(),
    authRequired: false,
  };

  const sync = {
    state: "connecting",
    attempt: 0,
    generation: 0,
    streamAbort: null,
    reconnectTimer: 0,
    lastMessageAt: 0,
    lastEventId: null,
    onlineSince: 0,
  };

  const SYNC_LABELS = {
    connecting: "Connecting…",
    online: "Live sync",
    reconnecting: "Reconnecting…",
    offline: "Disconnected",
    stale: "Stale data",
    auth: "Sign in required",
  };
  const SYNC_SHORT = {
    connecting: "Connecting",
    online: "Synced",
    reconnecting: "Reconnecting",
    offline: "Offline",
    stale: "Stale",
    auth: "Locked",
  };

  /* ---------- Toasts ---------- */
  function toast(message, tone = "info", timeout = 2800) {
    const root = $("#toasts");
    if (!root) return;
    const el = document.createElement("div");
    el.className = `toast${tone && tone !== "info" ? " is-" + tone : ""}`;
    const iconName = tone === "success" ? "check" : tone === "danger" ? "alert" : tone === "warning" ? "alert" : "info";
    el.innerHTML = `${icon(iconName)}<span>${esc(message)}</span>`;
    root.appendChild(el);
    window.setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, timeout);
  }

  async function copyText(text) {
    if (!text) return false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (err) { /* fall through */ }
    const helper = document.createElement("textarea");
    helper.value = text;
    helper.setAttribute("readonly", "");
    helper.style.position = "fixed";
    helper.style.opacity = "0";
    document.body.appendChild(helper);
    helper.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
    document.body.removeChild(helper);
    return ok;
  }

  function flashButton(button, text) {
    if (!button) return;
    const original = button.dataset.label || button.textContent;
    button.dataset.label = original;
    button.textContent = text;
    window.setTimeout(() => { if (button.isConnected) button.textContent = original; }, 1200);
  }

  /* ---------- API and auth ---------- */
  function authHeaders(extra = {}) {
    const headers = Object.assign({ Accept: "application/json" }, extra);
    if (authToken) headers.Authorization = `Bearer ${authToken}`;
    return headers;
  }

  function clearSavedToken() {
    authToken = "";
    try { window.sessionStorage.removeItem(SESSION_TOKEN_KEY); } catch (err) { /* ignore */ }
  }

  function openAuth(required = false, message = "") {
    const overlay = $("#auth-overlay");
    if (!overlay) return;
    setText("auth-title", required ? "Server token required" : "Connection token");
    setText("auth-description", required
      ? "Enter the dashboard token configured on this StreamKit server."
      : "Enter a dashboard token if your StreamKit server requires one.");
    setText("auth-note", required
      ? "The token stays in this browser session. Use HTTPS for remote connections."
      : "The token stays in this browser session.");
    const input = $("#auth-token-input");
    const err = $("#auth-error");
    if (err) { err.hidden = true; err.textContent = ""; }
    if (message && err) { err.hidden = false; err.textContent = message; }
    if (!overlay.open) overlay.showModal();
    if (input) {
      input.value = "";
      input.focus();
    }
  }

  function closeAuth() {
    const overlay = $("#auth-overlay");
    if (overlay?.open) overlay.close();
  }

  function forgetSavedToken() {
    const hadToken = Boolean(authToken);
    clearSavedToken();
    closeAuth();
    toast(hadToken ? "Saved session token removed." : "This session has no saved token.", "info", 2000);
    if (hadToken) retryNow();
  }

  function handleUnauthorized(message) {
    clearSavedToken();
    app.authRequired = true;
    sync.generation += 1;
    if (sync.streamAbort) { try { sync.streamAbort.abort(); } catch (err) { /* ignore */ } sync.streamAbort = null; }
    window.clearTimeout(sync.reconnectTimer);
    setSyncState("auth");
    openAuth(true, message || "Authentication required. Enter the dashboard token to continue.");
  }

  async function apiAction(url, options = {}) {
    const method = options.method || "GET";
    const headers = authHeaders(Object.assign({}, options.headers || {}));
    const opts = { method, headers, cache: "no-store" };
    if (options.action) headers["X-Streamkit-Action"] = options.action;
    if (options.body !== undefined && options.body !== null) {
      headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(options.body);
    }
    let res;
    try {
      res = await fetch(url, opts);
    } catch (err) {
      const error = new Error("Cannot reach the StreamKit server. Check that it is running and your connection is available.");
      error.network = true;
      throw error;
    }
    let data = null;
    try { data = await res.json(); } catch (err) { data = null; }
    if (res.status === 401) {
      handleUnauthorized(authToken ? "The token was rejected. Enter the correct dashboard token." : "");
      const error = new Error("Authentication required");
      error.status = 401;
      throw error;
    }
    if (!res.ok) {
      const error = new Error(data && data.error ? String(data.error) : `Request failed (HTTP ${res.status})`);
      error.status = res.status;
      error.data = data;
      throw error;
    }
    return data || {};
  }

  /* ---------- State application ---------- */
  function recordSample(state) {
    const stream = state.stream || {};
    if (!stream.measured || typeof stream.last_updated !== "number") return;
    const key = `${stream.last_updated}|${stream.status}|${stream.bitrate_kbps}|${stream.outgoing_bitrate_kbps}`;
    if (key === app.lastSampleKey) return;
    if (typeof stream.bitrate_kbps !== "number" && typeof stream.outgoing_bitrate_kbps !== "number") return;
    app.lastSampleKey = key;
    app.bitrateHistory.push({
      t: stream.last_updated * 1000,
      in: typeof stream.bitrate_kbps === "number" ? stream.bitrate_kbps : null,
      out: typeof stream.outgoing_bitrate_kbps === "number" ? stream.outgoing_bitrate_kbps : null,
      status: stream.status,
    });
    if (app.bitrateHistory.length > 240) app.bitrateHistory = app.bitrateHistory.slice(-240);
  }

  function applyState(next, source, options = {}) {
    if (!next || typeof next.revision !== "number") return false;
    const force = Boolean(options.force);
    if (app.state) {
      if (!force && next.revision <= app.state.revision) return false;
      if (force && next.revision < app.state.revision) {
        // A forced SSE snapshot is authoritative, for example after a server restart with a fresh revision counter.
        app.bitrateHistory = [];
        app.interruptions = [];
        app.lastSampleKey = "";
      }
    }
    const prevStatus = app.state && app.state.stream ? app.state.stream.status : null;
    app.state = next;
    app.alertSnapshotError = false;
    const stream = next.stream || {};
    if (prevStatus && (prevStatus === "live" || prevStatus === "degraded") && stream.status === "offline") {
      app.interruptions.unshift({
        at: Date.now() / 1000,
        from: prevStatus,
        to: stream.status,
        note: stream.note || "No configured ingest path is ready.",
      });
      if (app.interruptions.length > 40) app.interruptions.length = 40;
    }
    recordSample(next);
    app.authRequired = false;
    renderAll();
    return true;
  }

  async function loadSnapshot(options = {}) {
    const request = ++app.alertSnapshotRequest;
    app.alertSnapshotPending = true;
    if (app.page === "alerts") renderAlertsContent();
    try {
      const data = await apiAction("/api/state");
      if (request === app.alertSnapshotRequest) app.alertSnapshotError = false;
      const applied = applyState(data, "snapshot");
      if (!applied && !options.quiet) toast("Snapshot already up to date.", "info", 1600);
      return true;
    } catch (err) {
      if (err.status === 401) return false;
      if (request === app.alertSnapshotRequest) app.alertSnapshotError = true;
      if (!options.quiet) toast(err.message || "Could not load state.", "danger", 4000);
      return false;
    } finally {
      if (request === app.alertSnapshotRequest) {
        app.alertSnapshotPending = false;
        if (app.page === "alerts") renderAlertsContent();
      }
    }
  }

  /* ---------- Event stream (SSE over fetch, supports auth header) ---------- */
  function setSyncState(next) {
    if (sync.state === next) { updateChrome(); return; }
    sync.state = next;
    if (next === "online") sync.onlineSince = Date.now();
    updateChrome();
    if (app.page === "alerts") renderAlertsContent();
  }

  function parseSseBlock(raw) {
    let event = "message";
    const dataLines = [];
    let id = null;
    raw.split("\n").forEach((line) => {
      const clean = line.replace(/\r$/, "");
      if (!clean || clean.startsWith(":")) return;
      const idx = clean.indexOf(":");
      const field = idx >= 0 ? clean.slice(0, idx) : clean;
      let value = idx >= 0 ? clean.slice(idx + 1) : "";
      if (value.startsWith(" ")) value = value.slice(1);
      if (field === "event") event = value;
      else if (field === "data") dataLines.push(value);
      else if (field === "id") id = /^\d+$/.test(value) ? Number(value) : value;
    });
    let data = null;
    if (dataLines.length) {
      try { data = JSON.parse(dataLines.join("\n")); } catch (err) { data = null; }
    }
    return { event, data, id };
  }

  function handleSseMessage(message, gen) {
    if (gen !== sync.generation) return;
    sync.lastMessageAt = Date.now();
    const { event, data, id } = message;
    if (id !== null && id !== undefined) sync.lastEventId = id;
    if (event === "heartbeat") {
      if (sync.state !== "online") setSyncState("online");
      else updateChrome();
      if (app.state && data && typeof data.revision === "number" && data.revision > app.state.revision) {
        loadSnapshot({ quiet: true });
      }
      return;
    }
    if (event === "state" || event === "snapshot") {
      if (!data) return;
      if (sync.state !== "online") setSyncState("online");
      applyState(data, event === "snapshot" ? "sse-snapshot" : "sse", { force: event === "snapshot" });
    }
  }

  function scheduleReconnect() {
    if (sync.state === "auth") return;
    window.clearTimeout(sync.reconnectTimer);
    const attempt = sync.attempt;
    sync.attempt += 1;
    setSyncState(attempt >= 3 ? "offline" : "reconnecting");
    const delay = Math.min(10000, 800 * Math.pow(2, Math.min(attempt, 4))) + Math.floor(Math.random() * 250);
    sync.reconnectTimer = window.setTimeout(() => { connectStream(); }, delay);
  }

  async function connectStream() {
    window.clearTimeout(sync.reconnectTimer);
    if (sync.streamAbort) { try { sync.streamAbort.abort(); } catch (err) { /* ignore */ } }
    const gen = ++sync.generation;
    const controller = new AbortController();
    sync.streamAbort = controller;
    if (sync.state !== "online") setSyncState(sync.attempt === 0 ? "connecting" : "reconnecting");
    const headers = authHeaders({ Accept: "text/event-stream", "Cache-Control": "no-cache" });
    const since = app.state && typeof app.state.revision === "number" ? app.state.revision : null;
    const url = since !== null ? `/api/events?since=${encodeURIComponent(since)}` : "/api/events";
    try {
      const res = await fetch(url, { method: "GET", headers, signal: controller.signal, cache: "no-store" });
      if (gen !== sync.generation) return;
      if (res.status === 401) { handleUnauthorized(); return; }
      if (!res.ok || !res.body) throw new Error(`Event stream failed (HTTP ${res.status})`);
      sync.attempt = 0;
      sync.lastMessageAt = Date.now();
      setSyncState("online");
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, { stream: true });
        let idx;
        while ((idx = buffer.indexOf("\n\n")) >= 0) {
          const raw = buffer.slice(0, idx);
          buffer = buffer.slice(idx + 2);
          if (raw.trim()) handleSseMessage(parseSseBlock(raw), gen);
        }
      }
      throw new Error("Event stream closed");
    } catch (err) {
      if (gen !== sync.generation) return;
      if (controller.signal.aborted) return;
      if (sync.state === "auth") return;
      sync.lastMessageAt = 0;
      scheduleReconnect();
    }
  }

  async function retryNow() {
    window.clearTimeout(sync.reconnectTimer);
    sync.attempt = 0;
    if (sync.streamAbort) { try { sync.streamAbort.abort(); } catch (err) { /* ignore */ } sync.streamAbort = null; }
    setSyncState("reconnecting");
    const ok = await loadSnapshot({ quiet: true });
    if (sync.state === "auth") return;
    if (ok) {
      await connectStream();
      toast("State refreshed and event stream reconnected.", "success", 1800);
    } else {
      scheduleReconnect();
      toast("Server still unreachable. Showing last confirmed state.", "warning", 3200);
    }
  }

  async function refreshNow(button) {
    // Keep the Alerts retry control focusable while its request is in progress.
    if (button) {
      if (button.id !== "alerts-refresh") button.disabled = true;
      button.classList.add("is-pending");
    }
    const wasOffline = sync.state !== "online";
    const ok = await loadSnapshot({ quiet: true });
    if (button && button.isConnected) {
      if (button.id !== "alerts-refresh") button.disabled = false;
      button.classList.remove("is-pending");
    }
    if (sync.state === "auth") return;
    if (ok) {
      toast("Snapshot refreshed.", "success", 1500);
      if (wasOffline) { sync.attempt = 0; connectStream(); }
    } else {
      toast("Cannot refresh: server unreachable. Showing last confirmed state.", "danger", 3200);
      if (wasOffline) scheduleReconnect();
    }
  }

  function startWatchdogs() {
    window.setInterval(() => {
      if (sync.state === "online") {
        const hb = app.state && app.state.sync && typeof app.state.sync.heartbeat_seconds === "number" ? app.state.sync.heartbeat_seconds : 10;
        const limitMs = Math.max(15000, hb * 1000 * 2.5 + 2000);
        if (sync.lastMessageAt && Date.now() - sync.lastMessageAt > limitMs) setSyncState("stale");
      }
    }, 1000);
    // Slow fallback only while the event stream is unavailable. No aggressive polling while online.
    window.setInterval(() => {
      if (sync.state !== "online" && sync.state !== "auth" && !document.hidden) loadSnapshot({ quiet: true });
    }, 9000);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && sync.state !== "online" && sync.state !== "auth") retryNow();
    });
  }

  /* ---------- Commands (never optimistic; waits for server confirmation) ---------- */
  const makeCommandId = () => `cmd-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

  async function sendStateCommand(type, payload, options = {}) {
    if (!app.state) { toast("State is not ready yet.", "warning"); return { ok: false }; }
    if (app.commandBusy) { toast("Previous command is still awaiting server confirmation.", "warning"); return { ok: false, busy: true }; }
    if (options.confirmText && !(await confirmDialog({
      title: options.confirmTitle || "Confirm action",
      message: options.confirmText,
      confirmLabel: options.confirmLabel || "Continue",
      danger: options.confirmDanger !== false,
      opener: document.activeElement,
    }))) return { ok: false, cancelled: true };
    app.commandBusy = true;
    const kinds = options.pendingKinds || [];
    kinds.forEach((kind) => app.pendingKinds.add(kind));
    kinds.forEach((kind) => {
      $$(`[data-cmd="${kind}"]`).forEach((btn) => { btn.disabled = true; btn.classList.add("is-pending"); });
      if (kind === "automation-toggle") $$("[data-automation-toggle]").forEach((btn) => { btn.disabled = true; btn.classList.add("is-pending"); });
    });
    try {
      const expected = app.state.revision;
      const res = await apiAction("/api/state/command", {
        method: "POST",
        action: "state:write",
        body: { type, payload, expected_revision: expected, command_id: makeCommandId() },
      });
      if (res.state) applyState(res.state, "command");
      toast(`${options.successMessage || "Command confirmed"} · revision ${res.revision}`, "success", 2600);
      return { ok: true, data: res };
    } catch (err) {
      if (err.status === 409 && err.data && err.data.state) {
        applyState(err.data.state, "conflict");
        toast("State changed on another client. Snapshot refreshed — review and try again.", "warning", 5200);
        return { ok: false, conflict: true };
      }
      if (err.status !== 401) toast(err.message || "Command failed.", "danger", 4500);
      return { ok: false, error: err };
    } finally {
      app.commandBusy = false;
      kinds.forEach((kind) => app.pendingKinds.delete(kind));
      kinds.forEach((kind) => {
        $$(`[data-cmd="${kind}"]`).forEach((btn) => { btn.classList.remove("is-pending"); });
        if (kind === "automation-toggle") $$("[data-automation-toggle]").forEach((btn) => btn.classList.remove("is-pending"));
      });
      renderAll();
    }
  }

  async function runQuickCommand(kind) {
    const auto = app.state && app.state.automation;
    if (!auto) { toast("Automation state is not ready yet.", "warning"); return; }
    if (kind === "brb" && auto.manual_override === "brb") { toast("Manual BRB override is already active.", "info", 1800); return; }
    if (kind === "live" && auto.manual_override === "live") { toast("Manual Live override is already active.", "info", 1800); return; }
    if (kind === "auto" && auto.status === "automatic") { toast("Automation is already armed and automatic.", "info", 1800); return; }
    let payload;
    let message;
    if (kind === "brb") { payload = { manual_override: "brb" }; message = "BRB override set"; }
    else if (kind === "live") { payload = { manual_override: "live" }; message = "Live override set"; }
    else { payload = { enabled: true, manual_override: null }; message = "Automation returned to automatic"; }
    await sendStateCommand("automation.set", payload, { pendingKinds: [kind], successMessage: message });
  }

  async function toggleAutomation() {
    const auto = app.state && app.state.automation;
    if (!auto) return;
    if (auto.enabled) {
      await sendStateCommand("automation.set", { enabled: false }, {
        pendingKinds: ["automation-toggle"],
        confirmText: "Disable scene automation? Manual BRB and Live overrides stay available.",
        successMessage: "Automation disabled",
      });
    } else {
      await sendStateCommand("automation.set", { enabled: true }, {
        pendingKinds: ["automation-toggle"],
        successMessage: "Automation enabled",
      });
    }
  }

  async function updateTarget(select) {
    if (!app.state || !select) return;
    const next = select.value;
    if (next === app.state.settings.stream_target) return;
    select.disabled = true;
    await sendStateCommand("settings.update", { stream_target: next }, { successMessage: `Stream target set to ${next}` });
    renderAll();
  }

  async function runObsTest(button) {
    if (app.obsBusy) return;
    app.obsBusy = true;
    if (button) { button.disabled = true; button.classList.add("is-pending"); }
    syncCommandButtons();
    try {
      const result = await apiAction("/api/setup/obs/test", { method: "POST", action: "setup:write", body: {} });
      await loadSnapshot({ quiet: true });
      if (result.ok) toast("OBS connected. Scenes refreshed.", "success", 3200);
      else toast(`OBS test failed: ${result.error || "unknown error"}`, "danger", 4800);
    } catch (err) {
      if (err.status !== 401) toast(err.message || "OBS test failed.", "danger", 4500);
    } finally {
      app.obsBusy = false;
      if (button && button.isConnected) { button.disabled = false; button.classList.remove("is-pending"); }
      renderAll();
    }
  }

  async function acknowledgeAlerts(id, button) {
    if (app.alertBusy) return;
    app.alertBusy = true;
    if (button) { button.disabled = true; button.classList.add("is-pending"); }
    try {
      const res = await apiAction("/api/alerts/ack", { method: "POST", action: "alerts:write", body: id ? { id } : { all: true } });
      await loadSnapshot({ quiet: true });
      const count = Number(res.acknowledged || 0);
      if (!id) toast(count > 0 ? `Acknowledged ${count} alert${count === 1 ? "" : "s"}.` : "No unacknowledged alerts.", "success", 2600);
      else toast("Alert acknowledged and synced to all clients.", "success", 2600);
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Could not acknowledge alerts.", "danger", 4200);
    } finally {
      app.alertBusy = false;
      renderAll();
    }
  }

  async function revealEndpoints() {
    if (app.revealedEndpoints) return app.revealedEndpoints;
    const data = await apiAction("/api/setup/reveal", { method: "POST", action: "setup:write", body: { field: "ingest" } });
    app.revealedEndpoints = data.endpoints || {};
    return app.revealedEndpoints;
  }

  function revealedFieldValue(endpoints, sourceId, fieldKey) {
    if (!endpoints) return "";
    const item = sourceId === "backup" ? endpoints.backup : endpoints.primary;
    if (!item) return "";
    if (fieldKey === "rtmp") return item.rtmp_url || "";
    if (fieldKey === "srt") return item.srt_url || "";
    if (fieldKey === "obs-server") return item.obs_rtmp_server || "";
    if (fieldKey === "obs-key") return item.obs_stream_key || "";
    return "";
  }

  async function toggleSourceReveal(sourceId) {
    try {
      await revealEndpoints();
      if (app.revealedVisible.has(sourceId)) app.revealedVisible.delete(sourceId);
      else app.revealedVisible.add(sourceId);
      renderActivePage();
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Cannot reveal endpoints.", "danger", 4000);
    }
  }

  async function copySourceField(sourceId, fieldKey, button) {
    try {
      const endpoints = await revealEndpoints();
      const value = revealedFieldValue(endpoints, sourceId, fieldKey);
      const ok = await copyText(value);
      flashButton(button, ok ? "Copied!" : "Copy failed");
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Cannot reveal endpoints.", "danger", 4000);
    }
  }

  /* ---------- Charts (only measured data, real timestamps and units) ---------- */
  function niceCeil(value) {
    if (!Number.isFinite(value) || value <= 0) return 1000;
    const exp = Math.floor(Math.log10(value));
    const f = value / Math.pow(10, exp);
    let nf;
    if (f <= 1) nf = 1; else if (f <= 2) nf = 2; else if (f <= 5) nf = 5; else nf = 10;
    return nf * Math.pow(10, exp);
  }

  function drawChart(canvasId, emptyId) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    const width = Math.round(canvas.clientWidth || 0);
    if (!width) return;
    const height = 230;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.round(width * dpr) || canvas.height !== Math.round(height * dpr)) {
      canvas.width = Math.round(width * dpr);
      canvas.height = Math.round(height * dpr);
    }
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const points = app.bitrateHistory.filter((p) => typeof p.t === "number" && Number.isFinite(p.t));
    const numeric = points.filter((p) => typeof p.in === "number" || typeof p.out === "number");
    const empty = $(emptyId ? "#" + emptyId : "");
    if (empty) empty.hidden = numeric.length > 0;

    const left = 54, right = 14, top = 16, bottom = 26;
    const plotW = Math.max(40, width - left - right);
    const plotH = Math.max(40, height - top - bottom);

    const css = getComputedStyle(document.documentElement);
    const gridColor = css.getPropertyValue("--border").trim() || "#263140";
    const textColor = css.getPropertyValue("--muted").trim() || "#91a0b3";
    const accent = css.getPropertyValue("--accent").trim() || "#5b9dff";
    const success = css.getPropertyValue("--success").trim() || "#35d07f";
    const warning = css.getPropertyValue("--warning").trim() || "#f2b84b";

    if (!numeric.length) {
      ctx.strokeStyle = gridColor;
      ctx.lineWidth = 1;
      for (let i = 0; i <= 4; i += 1) {
        const y = Math.round(top + (plotH * i) / 4) + 0.5;
        ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + plotW, y); ctx.stroke();
      }
      return;
    }

    const minT = points[0].t;
    let maxT = points[points.length - 1].t;
    if (maxT - minT < 1000) maxT = minT + 1000;
    const threshold = app.state && app.state.automation && app.state.automation.thresholds ? app.state.automation.thresholds.low_bitrate_kbps : null;
    let peak = 0;
    numeric.forEach((p) => {
      if (typeof p.in === "number") peak = Math.max(peak, p.in);
      if (typeof p.out === "number") peak = Math.max(peak, p.out);
    });
    const yMax = niceCeil(Math.max(peak * 1.15, typeof threshold === "number" ? threshold * 1.1 : 0, 100));
    const xFor = (t) => left + ((t - minT) / (maxT - minT)) * plotW;
    const yFor = (v) => top + plotH - (Math.max(0, Math.min(v, yMax)) / yMax) * plotH;

    ctx.font = '11px "Cascadia Code", Consolas, "Segoe UI", monospace';
    ctx.textBaseline = "middle";

    // Horizontal grid and kbps labels.
    ctx.textAlign = "right";
    for (let i = 0; i <= 4; i += 1) {
      const value = yMax - (yMax * i) / 4;
      const y = Math.round(top + (plotH * i) / 4) + 0.5;
      ctx.strokeStyle = gridColor;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + plotW, y); ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.fillText(Math.round(value).toLocaleString("en-US"), left - 7, y);
    }

    // Vertical grid and real clock timestamps.
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (let i = 0; i <= 4; i += 1) {
      const t = minT + ((maxT - minT) * i) / 4;
      const x = Math.round(left + (plotW * i) / 4) + 0.5;
      ctx.strokeStyle = gridColor;
      ctx.beginPath(); ctx.moveTo(x, top); ctx.lineTo(x, top + plotH); ctx.stroke();
      ctx.fillStyle = textColor;
      ctx.fillText(fmtTime(t / 1000), Math.min(width - 26, Math.max(left + 20, x)), top + plotH + 7);
    }

    // Configured low-bitrate threshold from setup, only when measured data exists.
    if (typeof threshold === "number" && Number.isFinite(threshold) && threshold > 0 && threshold <= yMax) {
      const y = Math.round(yFor(threshold)) + 0.5;
      ctx.save();
      ctx.strokeStyle = warning;
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + plotW, y); ctx.stroke();
      ctx.restore();
      ctx.fillStyle = warning;
      ctx.textAlign = "left";
      ctx.textBaseline = "bottom";
      ctx.fillText(`Low threshold ${Math.round(threshold)} kbps`, left + 6, y - 4);
    }

    const drawSeries = (key, color, dashed) => {
      const series = points.filter((p) => typeof p[key] === "number" && Number.isFinite(p[key]));
      if (!series.length) return;
      ctx.save();
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      if (dashed) ctx.setLineDash([4, 3]);
      ctx.beginPath();
      series.forEach((p, i) => {
        const x = xFor(p.t);
        const y = yFor(p[key]);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.restore();
      if (series.length <= 40) {
        ctx.fillStyle = color;
        series.forEach((p) => {
          ctx.beginPath(); ctx.arc(xFor(p.t), yFor(p[key]), 2.4, 0, Math.PI * 2); ctx.fill();
        });
      }
    };
    drawSeries("out", success, true);
    drawSeries("in", accent, false);
  }

  function drawAllCharts() {
    if (!app.state) return;
    drawChart("bitrate-chart", "bitrate-empty");
    drawChart("live-chart", "live-empty");
    drawChart("network-chart", "network-empty");
  }

  /* ---------- Chrome: header, sidebar, status bar, mobile dock ---------- */
  function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  }

  function syncCommandButtons() {
    const auto = app.state ? app.state.automation : null;
    $$("[data-cmd]").forEach((btn) => {
      const kind = btn.dataset.cmd;
      const selected = Boolean(auto) && ((kind === "brb" && auto.manual_override === "brb") || (kind === "live" && auto.manual_override === "live") || (kind === "auto" && auto.status === "automatic"));
      btn.classList.toggle("is-selected", selected);
      btn.setAttribute("aria-pressed", selected ? "true" : "false");
      const pending = app.pendingKinds.has(kind);
      btn.classList.toggle("is-pending", pending);
      btn.disabled = !auto || app.commandBusy;
    });
    $$("[data-automation-toggle]").forEach((btn) => {
      const enabled = app.state ? app.state.automation.enabled : false;
      btn.textContent = enabled ? "Disable automation" : "Enable automation";
      btn.classList.toggle("is-pending", app.pendingKinds.has("automation-toggle"));
      btn.disabled = !app.state || app.commandBusy;
    });
    $$("[data-setting-target]").forEach((sel) => {
      if (app.state && sel.value !== app.state.settings.stream_target) sel.value = app.state.settings.stream_target;
      sel.disabled = !app.state || app.commandBusy;
    });
    $$("[data-obs-test]").forEach((btn) => {
      btn.disabled = app.obsBusy || app.authRequired;
      btn.classList.toggle("is-pending", app.obsBusy);
    });
  }

  function updateChrome() {
    const state = app.state;
    const syncState = sync.state;

    // Topbar sync pill and revision.
    const pill = $("#sync-pill");
    if (pill) pill.className = `sync-pill sync-${syncState}`;
    setText("sync-label", SYNC_LABELS[syncState] || syncState);
    setText("revision-label", state ? `rev ${state.revision}` : "rev —");

    // Sidebar server card.
    const apiDot = $("#sidebar-api-dot");
    const apiTone = syncState === "online" ? "dot-success" : syncState === "reconnecting" || syncState === "connecting" || syncState === "stale" ? "dot-warning" : "dot-danger";
    if (apiDot) apiDot.className = `status-dot ${apiTone}`;
    const apiLabels = { online: "Server connected", reconnecting: "Reconnecting…", connecting: "Connecting…", offline: "Server unreachable", stale: "Heartbeat stale", auth: "Token required" };
    setText("sidebar-api-label", apiLabels[syncState] || syncState);
    const health = state && state.health ? state.health : null;
    setText("sidebar-api-meta", health && health.version ? `StreamKit v${health.version} · ${deploymentLabel(state.setup)}` : "Local StreamKit server");
    setText("sidebar-sync-meta", state ? `State revision ${state.revision} · ${state.sync ? state.sync.transport.toUpperCase() : "SSE"}` : "Waiting for first snapshot");

    // Stale banner.
    const banner = $("#sync-banner");
    const bannerText = $("#sync-banner-text");
    if (banner && bannerText) {
      if (syncState === "reconnecting") {
        banner.hidden = false;
        banner.className = "sync-banner is-warning";
        bannerText.textContent = `Connection lost. Reconnecting… Showing last confirmed state${state ? ` (revision ${state.revision})` : ""}.`;
      } else if (syncState === "offline") {
        banner.hidden = false;
        banner.className = "sync-banner";
        bannerText.textContent = `Disconnected from the StreamKit server. Showing last confirmed state${state ? ` (revision ${state.revision})` : ""}. Retrying in the background.`;
      } else if (syncState === "auth") {
        banner.hidden = false;
        banner.className = "sync-banner is-warning";
        bannerText.textContent = "This server requires a dashboard token to load the dashboard.";
      } else if (syncState === "stale") {
        banner.hidden = false;
        banner.className = "sync-banner is-warning";
        bannerText.textContent = `No heartbeat from the server. Data may be stale (last confirmed revision ${state ? state.revision : "—"}).`;
      } else {
        banner.hidden = true;
      }
    }

    setText("sync-retry-btn", syncState === "auth" ? "Enter token" : "Retry now");

    // Nav badges.
    const liveBadge = $("#nav-live-badge");
    if (liveBadge) {
      const live = state && state.stream && state.stream.status === "live";
      liveBadge.hidden = !live;
    }
    const alertBadge = $("#nav-alert-badge");
    if (alertBadge) {
      const count = state && state.alerts ? Number(state.alerts.unread_count || 0) : 0;
      alertBadge.hidden = count <= 0;
      alertBadge.textContent = String(count);
    }
    const setupDot = $("#nav-setup-dot");
    if (setupDot) {
      const configured = Boolean(state && state.setup && state.setup.configured);
      setupDot.className = `nav-dot${configured ? " is-ok" : ""}`;
      setupDot.title = configured ? "Setup saved" : "Setup not completed";
    }

    // Status bar.
    const stream = state ? state.stream : null;
    const streamPill = $("#pill-stream");
    if (streamPill) streamPill.className = `pill pill-${stream ? streamTone(stream.status) : "neutral"}`;
    setText("pill-stream-text", stream ? stream.status_label || "Status unavailable" : "Stream unavailable");
    const obs = state ? state.obs : null;
    const obsPill = $("#pill-obs");
    if (obsPill) obsPill.className = `pill pill-${obs ? obsTone(obs) : "neutral"}`;
    setText("pill-obs-text", obs ? `${obs.status_label || "Not checked"}${obs.current_scene ? " · " + obs.current_scene : ""}` : "OBS not checked");
    const syncPill = $("#pill-sync");
    if (syncPill) {
      const tone = syncState === "online" ? "success" : syncState === "connecting" || syncState === "reconnecting" || syncState === "stale" ? "warning" : "danger";
      syncPill.className = `pill pill-${tone}`;
    }
    setText("pill-sync-text", `${SYNC_LABELS[syncState] || syncState}${state ? " · rev " + state.revision : ""}`);
    setText("pill-deployment", state ? `${deploymentLabel(state.setup)} · no cloud account` : "Self-hosted");

    renderMobileChrome();
    syncCommandButtons();
  }

  function renderMobileChrome() {
    const state = app.state;
    const stream = state ? state.stream : null;
    const obs = state ? state.obs : null;
    const auto = state ? state.automation : null;
    const dot = $("#dock-dot");
    if (dot) dot.className = `status-dot dot-${stream ? streamTone(stream.status) : "muted"}`;
    setText("dock-status", stream ? stream.status_label || "Unavailable" : "Unavailable");
    setText("dock-bitrate", stream && stream.measured ? fmtKbps(stream.bitrate_kbps) : "No measurement");
    setText("dock-uptime", stream && typeof stream.uptime_seconds === "number" ? fmtDuration(stream.uptime_seconds) : "");
    setText("dock-scene", obs && obs.current_scene ? obs.current_scene : obs && obs.status === "failed" ? "OBS failed" : "Not reported");
    setText("dock-sync", SYNC_SHORT[sync.state] || sync.state);
    const syncEl = $("#dock-sync");
    if (syncEl) syncEl.style.color = sync.state === "online" ? "var(--success)" : sync.state === "connecting" || sync.state === "reconnecting" || sync.state === "stale" ? "var(--warning)" : "var(--danger)";
    const dock = $("#mobile-dock");
    if (dock) dock.dataset.autoStatus = auto ? auto.status : "";
    if (!$("#mobile-sheet").hidden) renderMobileSheet();
  }

  function renderMobileSheet() {
    const state = app.state;
    if (!state) return;
    const stream = state.stream, obs = state.obs, auto = state.automation;
    const sheetState = $("#mobile-sheet-state");
    if (sheetState) {
      sheetState.innerHTML = `
        <div class="row-between"><span class="note-line">Stream</span>${badge(stream.status_label || "Unavailable", streamBadgeTone(stream.status))}</div>
        <div class="row-between"><span class="note-line">Automation</span>${badge(auto.status_label || auto.status, autoBadgeTone(auto))}</div>
        <div class="row-between"><span class="note-line">OBS</span>${badge(obs.status_label || "Not checked", obsBadgeTone(obs))}</div>
        <div class="row-between"><span class="note-line">Sync</span>${badge(SYNC_LABELS[sync.state] || sync.state, sync.state === "online" ? "success" : sync.state === "auth" || sync.state === "offline" ? "danger" : "warning")}</div>`;
    }
    const scenesEl = $("#dock-scenes");
    const scenesNote = $("#dock-scenes-note");
    if (scenesEl) {
      if (obs.scenes && obs.scenes.length) {
        scenesEl.innerHTML = obs.scenes.map((scene) =>
          `<button class="scene-chip${scene === obs.current_scene ? " is-current" : ""} is-disabled" type="button" disabled title="Scene switching is not connected yet">${obs.current_scene === scene ? icon("check") : ""}${esc(scene)}</button>`
        ).join("");
        if (scenesNote) scenesNote.textContent = obs.control_supported ? "Select a scene to switch OBS." : "Scene switching is not connected yet. These are scenes reported by the last OBS probe.";
      } else {
        scenesEl.innerHTML = "";
        if (scenesNote) scenesNote.textContent = "No OBS scenes discovered. Run an OBS connection test in OBS Control.";
      }
    }
    const alertCount = $("#dock-alert-count");
    if (alertCount) {
      const unread = state.alerts ? Number(state.alerts.unread_count || 0) : 0;
      alertCount.textContent = unread > 0 ? `(${unread} unread)` : "";
    }
  }

  function syncModalState() {
    const state = app.state;
    if (!state) return;
    // Refresh only the open sheet contents; it is rebuilt on each state event.
    if (!$("#mobile-sheet").hidden) renderMobileSheet();
  }

  /* ---------- Overview renderer ---------- */
  function renderOverview() {
    const state = app.state;
    if (!state) return;
    const stream = state.stream, mon = state.monitoring, obs = state.obs, auto = state.automation, setup = state.setup, health = state.health;

    // Stream status card.
    const streamDot = $("#ov-stream-dot");
    if (streamDot) streamDot.className = `status-dot status-dot-lg dot-${streamTone(stream.status)}`;
    setText("ov-stream-status", stream.status_label || "Status unavailable");
    const sb = $("#stream-status-badge");
    if (sb) { sb.className = `badge badge-${streamBadgeTone(stream.status)}`; sb.textContent = stream.measured ? (stream.stale ? "Stale" : "Measured") : "Unavailable"; }
    setText("ov-bitrate", fmtKbps(stream.bitrate_kbps));
    setText("ov-outgoing", fmtKbps(stream.outgoing_bitrate_kbps));
    setText("ov-uptime", fmtDuration(stream.uptime_seconds));
    setText("ov-ingest-proto", stream.active_ingest || "—");
    const streamNote = $("#ov-stream-note");
    if (streamNote) {
      streamNote.className = "note-line" + (stream.stale ? " is-warning" : "");
      streamNote.textContent = stream.stale && stream.measured
        ? `Stale measurement: last sample ${fmtRelative(stream.last_updated)}. ${stream.note || ""}`.trim()
        : (stream.note || "No measured stream data is available.");
    }
    const up = $("#ov-stream-updated");
    if (up) {
      up.className = "meta-chip" + (stream.stale && stream.measured ? " is-warning" : "");
      up.innerHTML = `${icon("clock")}${stream.last_updated ? `Sampled ${esc(fmtRelative(stream.last_updated))}` : "Not sampled"}`;
    }

    // Ingest health card.
    const sources = state.sources || [];
    const ingestBadge = $("#ov-ingest-badge");
    let ibTone = "neutral", ibText = "Not measured";
    if (mon.status === "measured") {
      if (mon.primary_ready) { ibTone = "success"; ibText = "Primary ready"; }
      else if (mon.backup_ready) { ibTone = "warning"; ibText = "Backup live"; }
      else { ibTone = "danger"; ibText = "Offline"; }
    }
    if (ingestBadge) { ingestBadge.className = `badge badge-${ibTone}`; ingestBadge.textContent = ibText; }
    setText("ov-ingest-source", sources.length ? `${sources.length} configured ingest path${sources.length === 1 ? "" : "s"}` : "No configured ingest");
    const ingestList = $("#ov-ingest-list");
    if (ingestList) {
      if (!sources.length) {
        ingestList.innerHTML = emptyState("server", "No ingest configured", "Complete first-run setup to create ingest endpoints.");
      } else {
        ingestList.innerHTML = sources.map((src) => {
          const ready = src.ready === true ? badge("Ready", "success") : src.ready === false ? badge("Not ready", "danger") : badge("Not measured", "neutral");
          return `<div class="row-item"><div class="row-item-main"><strong>${esc(src.label)}</strong><span>${esc(String(src.protocol || "").toUpperCase())} · ${esc(src.source_type || "source")}</span></div><div class="row-item-side">${ready}</div></div>`;
        }).join("");
      }
    }
    const ingestNote = $("#ov-ingest-note");
    if (ingestNote) ingestNote.textContent = mon.note || "Path readiness comes from the local relay API.";
    const qualityEl = $("#ov-quality");
    if (qualityEl) {
      const q = stream.quality || {};
      const qtone = qualityTone(q.status);
      qualityEl.className = "meta-chip" + (qtone === "warning" ? " is-warning" : qtone === "success" ? " is-success" : "");
      qualityEl.innerHTML = `${icon("activity")}Quality: ${esc(q.label || "Unavailable")}`;
    }

    // OBS card.
    const sceneEl = $("#ov-scene");
    if (sceneEl) sceneEl.textContent = obs.current_scene || (obs.status === "failed" ? "Connection failed" : "Not reported");
    const ob = $("#ov-obs-badge");
    if (ob) { ob.className = `badge badge-${obsBadgeTone(obs)}`; ob.textContent = obs.status_label || "Not checked"; }
    setText("ov-obs-version", obs.version || "—");
    setText("ov-obs-checked", obs.checked_at ? `${fmtDateTime(obs.checked_at)} (${fmtRelative(obs.checked_at)})` : "Never");
    const obsNote = $("#ov-obs-note");
    if (obsNote) { obsNote.className = "note-line" + (obs.stale && obs.connected ? " is-warning" : ""); obsNote.textContent = obs.note || "Run an OBS connection test to discover scenes."; }
    const obsStale = $("#ov-obs-stale");
    if (obsStale) {
      if (obs.checked_at) {
        obsStale.className = "meta-chip" + (obs.stale ? " is-warning" : " is-success");
        obsStale.innerHTML = `${icon("shield")}${obs.stale ? "Stale probe" : "Probe fresh"}`;
      } else {
        obsStale.className = "meta-chip";
        obsStale.innerHTML = `${icon("shield")}No probe`;
      }
    }

    // Broadcast chain card.
    const chain = $("#ov-chain");
    if (chain) {
      const encoder = (state.servers || []).find((item) => item.role === "encoder");
      const nodes = [
        { label: "OBS", value: obs.current_scene || (obs.status === "connected" ? "Connected" : "—"), status: obs.connected === true ? (obs.stale ? "warn" : "on") : obs.connected === false ? "off" : "", text: obs.connected === true ? (obs.stale ? "Stale probe" : "Online") : obs.connected === false ? "Probe failed" : "Not checked" },
        { label: "Encoder", value: encoder ? encoder.name : "—", status: encoder ? "warn" : "", text: encoder ? "Registered" : "Not registered" },
        { label: "Relay", value: "MediaMTX", status: mon.status === "measured" ? (stream.status === "live" ? "on" : stream.status === "degraded" ? "warn" : "off") : "", text: mon.status === "measured" ? (stream.status === "live" ? "Path ready" : stream.status === "degraded" ? "Backup ready" : "No path ready") : "Unavailable" },
        { label: "Target", value: state.settings.stream_target, status: "", text: "Configured" },
      ];
      chain.innerHTML = nodes.map((n) =>
        `<div class="chain-node${n.status ? " is-" + n.status : ""}"><span>${esc(n.label)}</span><strong title="${esc(n.value)}">${esc(n.value)}</strong><small><span class="status-dot dot-${n.status === "on" ? "success" : n.status === "warn" ? "warning" : n.status === "off" ? "danger" : "muted"}"></span>${esc(n.text)}</small></div>`
      ).join("");
    }
    setText("ov-chain-note", mon.status === "measured" ? "Component indicators reflect real probes only. Encoder registrations do not expose a live probe yet." : "Monitoring is unavailable, so relay and ingest readiness cannot be measured.");
    const chainBadge = $("#ov-chain-badge");
    if (chainBadge) chainBadge.textContent = setup && setup.configured ? deploymentLabel(setup) : "No setup";
    const depMeta = $("#ov-deployment");
    if (depMeta) depMeta.innerHTML = `${icon("deploy")}${esc(deploymentLabel(setup))}`;

    // Automation card.
    const ab = $("#ov-automation-badge");
    if (ab) { ab.className = `badge badge-${autoBadgeTone(auto)}`; ab.textContent = auto.status_label || auto.status; }
    setText("ov-automation-status", auto.status_label || auto.status);
    setText("ov-automation-note", auto.note || "Synced across connected clients.");
    const transport = $("#ov-automation-transport");
    if (transport) {
      transport.className = "meta-chip" + (auto.transport_connected ? " is-success" : " is-warning");
      transport.innerHTML = `${icon("alert")}${auto.transport_connected ? "OBS output connected" : "OBS output not connected"}`;
    }

    // Encoder & ingest card.
    const encoderList = $("#ov-encoder");
    if (encoderList) {
      const encoder = (state.servers || []).find((item) => item.role === "encoder");
      const rows = [];
      if (encoder) rows.push(`<div class="row-item"><div class="row-item-main"><strong>${esc(encoder.name)}</strong><span>${esc(encoder.type || "encoder")} · ${esc(formatHostPort(encoder.host, encoder.port))}</span></div><div class="row-item-side">${badge("Registered", "accent")}</div></div>`);
      else rows.push(`<div class="row-item"><div class="row-item-main"><strong>No encoder registered</strong><span>Add one in Deployment to describe your setup</span></div><div class="row-item-side">${badge("Not set", "neutral")}</div></div>`);
      const activeSource = stream.active_source || (sources[0] ? sources[0].obs_stream_key : null);
      rows.push(`<div class="row-item"><div class="row-item-main"><strong>Active ingest source</strong><span>${esc(activeSource ? `Masked path ${activeSource}` : "No ingest path configured")}</span></div><div class="row-item-side">${badge(stream.measured ? (stream.status === "live" ? "Primary live" : stream.status === "degraded" ? "Backup live" : "Not live") : "Not measured", stream.measured ? (stream.status === "live" ? "success" : stream.status === "degraded" ? "warning" : "danger") : "neutral")}</div></div>`);
      rows.push(`<div class="row-item"><div class="row-item-main"><strong>Destination target</strong><span>${esc(state.settings.stream_target)} · delivery not verified by StreamKit</span></div><div class="row-item-side">${badge("Configured", "neutral")}</div></div>`);
      encoderList.innerHTML = rows.join("");
    }

    // Server resources card.
    const resBadge = $("#ov-resources-badge");
    const resList = $("#ov-resources");
    if (resList) {
      if (!health || health.status === "error") {
        if (resBadge) { resBadge.className = "badge badge-danger"; resBadge.textContent = "Error"; }
        resList.innerHTML = stateBox("danger", "alert", "Health unavailable", health && health.error ? health.error : "The local health endpoint returned no data.");
      } else {
        if (resBadge) { resBadge.className = "badge badge-success"; resBadge.textContent = "Healthy"; }
        const disk = health.disk || {};
        const usedPct = typeof disk.used_bytes === "number" && typeof disk.total_bytes === "number" && disk.total_bytes > 0 ? (disk.used_bytes / disk.total_bytes) * 100 : null;
        resList.innerHTML = [
          `<div class="row-item"><div class="row-item-main"><strong>Server uptime</strong><span>PID ${esc(health.pid)} · Python ${esc(health.python_version)}</span></div><div class="row-item-side"><span class="mono">${esc(fmtDuration(health.uptime_seconds))}</span></div></div>`,
          `<div class="row-item"><div class="row-item-main"><strong>Disk usage</strong><span>${esc(disk.path || "working directory")} · ${esc(fmtBytes(disk.free_bytes))} free of ${esc(fmtBytes(disk.total_bytes))}</span></div><div class="row-item-side"><span class="mono">${usedPct === null ? "—" : Math.round(usedPct) + "%"}</span></div></div>`,
          `<div class="metric-bar" aria-hidden="true"><span style="width:${usedPct === null ? 0 : Math.max(0, Math.min(100, usedPct))}%"></span></div>`,
          `<div class="row-item"><div class="row-item-main"><strong>Platform</strong><span>${esc(health.platform || "unknown")}</span></div></div>`,
        ].join("");
      }
    }

    // Recent events card.
    const events = state.activity || [];
    const ev = $("#ov-events");
    if (ev) {
      if (!events.length) {
        ev.innerHTML = emptyState("clock", "No synced events yet", "Commands, setup changes and probes will appear here.");
      } else {
        ev.innerHTML = events.slice(0, 6).map((item) =>
          `<div class="event-item"><span class="event-dot"></span><div class="event-main"><strong>${esc(item.message)}</strong><span>${esc(fmtDateTime(item.at))} · rev ${esc(item.revision)} · ${esc(item.type || "event")}</span></div></div>`
        ).join("");
      }
    }

    // Setup banner.
    const onboarding = $("#onboarding-banner");
    if (onboarding) onboarding.hidden = !(setup && setup.configured === false);

    drawAllCharts();
  }

  /* ---------- Shared page fragments ---------- */
  function qualityBadge(q) {
    return badge(q && q.label ? q.label : "Unavailable", q && q.status === "stable" ? "success" : q && q.status === "low" ? "warning" : q && q.status === "offline" ? "danger" : q && q.status === "measuring" ? "accent" : "neutral");
  }

  function cmdButton(kind, label, tone = "secondary") {
    return `<button class="btn btn-${tone}" type="button" data-cmd="${kind}"><span class="btn-dot"></span>${esc(label)}</button>`;
  }

  function targetSelect() {
    const settings = app.state.settings;
    const options = (settings.available_targets || []).map((target) => `<option value="${esc(target)}"${target === settings.stream_target ? " selected" : ""}>${esc(target)}</option>`).join("");
    return `<select data-setting-target aria-label="Stream target">${options}</select>`;
  }

  function eventItems(items, limit = 12) {
    if (!items || !items.length) return emptyState("clock", "No synced events yet", "Commands, setup changes and probe results appear here after the server confirms them.");
    return `<div class="event-list">${items.slice(0, limit).map((item) =>
      `<div class="event-item"><span class="event-dot"></span><div class="event-main"><strong>${esc(item.message)}</strong><span>${esc(fmtDateTime(item.at))} · rev ${esc(item.revision)} · ${esc(item.type || "event")}</span></div></div>`
    ).join("")}</div>`;
  }

  function chartCard(canvasId, emptyId, metaId, title) {
    return `<article class="card chart-card">
      <header class="card-head"><div class="card-title"><span class="card-icon">${icon("activity")}</span><div><h3>${esc(title)}</h3><span class="card-sub">Measured from relay path byte counters</span></div></div>
      <div class="chart-legend"><span class="legend-item"><span class="legend-swatch legend-in"></span>Incoming</span><span class="legend-item"><span class="legend-swatch legend-out"></span>Outgoing</span></div></header>
      <div class="card-body chart-body"><div class="chart-wrap"><canvas id="${canvasId}" height="230" aria-label="Measured incoming and outgoing bitrate over time in kbps"></canvas><div class="chart-empty" id="${emptyId}">${icon("activity")}<span>No measured bitrate samples yet.</span><small>Start a stream and keep this page connected. No values are invented.</small></div></div>
      <div class="chart-meta"><span id="${metaId}">Waiting for measured samples</span><span>Unit: kbps · timestamps are local clock time</span></div></div></article>`;
  }

  function updateChartMeta(metaId) {
    const el = document.getElementById(metaId);
    if (!el) return;
    const pts = app.bitrateHistory.filter((p) => typeof p.in === "number" || typeof p.out === "number");
    if (!pts.length) { el.textContent = "Waiting for measured samples"; return; }
    const last = pts[pts.length - 1];
    const first = pts[0];
    const span = Math.max(0, Math.round((last.t - first.t) / 1000));
    el.textContent = `Latest in ${fmtKbps(last.in)} · out ${fmtKbps(last.out)} · ${pts.length} sample${pts.length === 1 ? "" : "s"} over ${fmtDuration(span)}`;
  }

  /* ---------- Live Control ---------- */
  function renderLiveContent() {
    const state = app.state;
    const root = $("#live-content");
    if (!state || !root) return;
    const s = state.stream, obs = state.obs, auto = state.automation, q = s.quality || {};
    const staleNote = s.measured && s.stale ? `Stale measurement: last sample ${fmtRelative(s.last_updated)}.` : "";
    root.innerHTML = `
      <div class="content-grid">
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("live")}</span><h3>Stream health</h3></div>${badge(s.status_label || "Unavailable", streamBadgeTone(s.status))}</header>
            <div class="card-body">
              <div class="metric-value"><span class="status-dot status-dot-lg dot-${streamTone(s.status)}"></span><span>${esc(s.status_label || "Status unavailable")}</span></div>
              <dl class="data-grid">
                ${field("Incoming bitrate", fmtKbps(s.bitrate_kbps))}
                ${field("Outgoing bitrate", fmtKbps(s.outgoing_bitrate_kbps))}
                ${field("Stream uptime", fmtDuration(s.uptime_seconds))}
                ${field("Connection quality", q.label || "Unavailable")}
                ${field("Active ingest", s.active_ingest || "—")}
                ${field("Active source", s.active_source || "—", true)}
                ${field("Measured from", s.source || "MediaMTX API")}
                ${field("Last sample", s.last_updated ? `${fmtDateTime(s.last_updated)} (${fmtRelative(s.last_updated)})` : "Not sampled")}
              </dl>
              ${s.measured ? stateBox(s.stale ? "warning" : (q.status === "stable" ? "success" : q.status === "low" ? "warning" : ""), q.status === "stable" ? "check" : "info", s.stale ? "Stale stream data" : `Quality: ${q.label || "Unavailable"}`, `${staleNote} ${q.basis || ""} ${s.note || ""}`.trim()) : stateBox("warning", "alert", "Stream status is unavailable", s.note || "No measured data is available.")}
              <p class="note-line">Start and stop are controlled by your encoder and relay. Remote stream start/stop is not implemented in this build.</p>
            </div>
          </article>
          ${chartCard("live-chart", "live-empty", "live-chart-meta", "Bitrate during this session")}
        </div>
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("automation")}</span><h3>Quick controls</h3></div>${badge(auto.status_label || auto.status, autoBadgeTone(auto))}</header>
            <div class="card-body control-panel">
              <div class="override-status"><div><strong>${esc(auto.status_label || auto.status)}</strong><div class="control-desc">Automation ${auto.enabled ? "enabled" : "disabled"}${auto.manual_override ? ` · manual override: ${esc(auto.manual_override.toUpperCase())}` : ""} · confirmed at revision ${state.revision}</div></div></div>
              <div class="segmented">${cmdButton("brb", "BRB override", "warning")}${cmdButton("live", "Live override", "success")}${cmdButton("auto", "Return to auto", "secondary")}</div>
              <div class="row-between"><button class="btn btn-secondary btn-block" type="button" data-automation-toggle>Disable automation</button></div>
              <p class="control-desc">${esc(auto.note || "")}</p>
              <hr class="divider">
              <div class="field"><label class="field-label" for="live-target-select">Stream target</label><div id="live-target-select">${targetSelect()}</div><span class="field-hint">Synced preference only. StreamKit does not change your encoder's destination automatically.</span></div>
              <p class="control-desc">Commands are sent with the current revision and confirmed by the authoritative server before success is shown.</p>
            </div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("obs")}</span><h3>OBS scene</h3></div>${badge(obs.status_label || "Not checked", obsBadgeTone(obs))}</header>
            <div class="card-body">
              <div class="metric-value metric-value-sm">${esc(obs.current_scene || "Not reported")}</div>
              <p class="note-line${obs.stale && obs.connected ? " is-warning" : ""}">${esc(obs.note || "Run an OBS connection test to discover scenes.")}</p>
              <div class="row"><button class="btn btn-secondary" type="button" data-obs-test>Test OBS connection</button><button class="link-btn" type="button" data-page="obs">OBS Control ${icon("chevron")}</button></div>
            </div>
          </article>
        </div>
      </div>
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("clock")}</span><h3>Recent synced events</h3></div><span class="meta-chip">${icon("wifi")}Server confirmed</span></header>
        <div class="card-body">${eventItems(state.activity || [], 12)}</div>
      </article>`;
    updateChartMeta("live-chart-meta");
    drawAllCharts();
  }

  /* ---------- Network Monitoring ---------- */
  function renderNetworkContent() {
    const state = app.state;
    const root = $("#network-content");
    if (!state || !root) return;
    const s = state.stream, mon = state.monitoring, q = s.quality || {};
    const measured = mon.status === "measured";
    const sampled = $("#network-sampled");
    if (sampled) {
      sampled.className = "meta-chip" + (mon.updated_at ? (s.stale ? " is-warning" : " is-success") : "");
      sampled.innerHTML = `${icon("clock")}${mon.updated_at ? `Sampled ${esc(fmtRelative(mon.updated_at))}` : "Not sampled"}`;
    }
    const paths = mon.paths || [];
    const pathRows = paths.map((p) => `<tr>
      <td>${esc(labelize(p.role || "other"))}</td>
      <td class="mono">${esc(p.name || "—")}</td>
      <td>${p.ready ? badge("Ready", "success") : badge("Not ready", "danger")}</td>
      <td class="mono">${fmtKbps(p.incoming_bitrate_kbps)}</td>
      <td class="mono">${fmtKbps(p.outgoing_bitrate_kbps)}</td>
      <td class="mono">${esc(p.reader_count)}</td>
      <td class="mono">${esc(p.inbound_frames_in_error)}</td>
      <td>${esc(p.source_type || "—")}</td>
      <td>${esc((p.tracks || []).join(", ") || "—")}</td>
    </tr>`).join("");
    const interruptions = app.interruptions || [];
    const timeline = interruptions.length
      ? `<div class="timeline">${interruptions.map((item) => `<div class="timeline-item"><time>${esc(fmtTime(item.at))}</time><div><strong>${esc(labelize(item.from))} → ${esc(labelize(item.to))}</strong><div class="note-line">${esc(item.note)}</div></div></div>`).join("")}</div>`
      : emptyState("activity", "No interruptions observed this session", "This browser records live-to-offline transitions while connected. It is not a server-side history log.");
    root.innerHTML = `
      <div class="metric-grid">
        <article class="card metric-card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("arrow-down")}</span><h3>Incoming bitrate</h3></div>${qualityBadge(q)}</header><div class="card-body"><div class="metric-value">${esc(fmtKbps(s.bitrate_kbps))}</div><p class="note-line">${esc(q.basis || "No measured bitrate is available.")}</p><div class="card-foot"><span class="meta-chip">${icon("clock")}${mon.updated_at ? esc(fmtRelative(mon.updated_at)) : "Not sampled"}</span></div></div></article>
        <article class="card metric-card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("arrow-up")}</span><h3>Outgoing bitrate</h3></div></header><div class="card-body"><div class="metric-value">${esc(fmtKbps(s.outgoing_bitrate_kbps))}</div><p class="note-line">Measured from relay bytes sent to readers. ${esc(q.label || "Unavailable")}.</p><div class="card-foot"><span class="meta-chip">${icon("live")}${esc(s.active_ingest || "No active ingest")}</span></div></div></article>
        <article class="card metric-card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("clock")}</span><h3>Connection health</h3></div>${badge(s.status_label || "Unavailable", streamBadgeTone(s.status))}</header><div class="card-body"><div class="metric-value">${esc(fmtDuration(s.uptime_seconds))}</div><p class="note-line">Stream uptime from relay online time. Active source: <span class="mono">${esc(s.active_source || "—")}</span>.</p><div class="card-foot"><span class="meta-chip">${icon("shield")}${s.measured ? (s.stale ? "Stale data" : "Measured") : "Not measured"}</span></div></div></article>
        <article class="card metric-card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("network")}</span><h3>Relay API</h3></div>${badge(measured ? "Measured" : "Unavailable", measured ? "success" : "neutral")}</header><div class="card-body"><div class="metric-value metric-value-sm">${esc(mon.status === "measured" ? (mon.source === "Local SSH tunnel" ? "Tunnel reachable" : "MediaMTX reachable") : "No measurement")}</div><p class="note-line">${esc(mon.note || "No monitoring sample yet.")}</p><div class="card-foot"><span class="meta-chip">${icon("shield")}${esc(mon.source || "MediaMTX API")}</span><span class="mono note-line">${esc(mon.api_url || "No API URL")}</span></div></div></article>
      </div>
      ${!measured ? stateBox(mon.error_code === "remote_relay" ? "warning" : "warning", "alert", "Relay monitoring is unavailable", mon.note || "No measured data is available.") : ""}
      <div class="content-grid">
        ${chartCard("network-chart", "network-empty", "network-chart-meta", "Incoming and outgoing bitrate")}
        <article class="card">
          <header class="card-head"><div class="card-title"><span class="card-icon">${icon("activity")}</span><h3>Session interruption history</h3></div><span class="meta-chip">Client-observed</span></header>
          <div class="card-body">${timeline}</div>
        </article>
      </div>
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("server")}</span><h3>Relay paths</h3></div><span class="meta-chip">${paths.length} path${paths.length === 1 ? "" : "s"} reported</span></header>
        <div class="card-body">
          ${measured && paths.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Role</th><th>Path (masked)</th><th>Ready</th><th>Incoming</th><th>Outgoing</th><th>Readers</th><th>Frame errors</th><th>Source</th><th>Tracks</th></tr></thead><tbody>${pathRows}</tbody></table></div>` : measured ? emptyState("server", "Relay reachable, no paths reported", "MediaMTX returned no active paths. Start publishing from your encoder.") : emptyState("wifi-off", "No path measurements", "The local MediaMTX API is not reachable from this dashboard location, so path data is unavailable.")}
          <p class="note-line">Bitrate is derived from byte-counter deltas between two samples. Path names are masked; stream keys are never shown here.</p>
        </div>
      </article>`;
    updateChartMeta("network-chart-meta");
    drawAllCharts();
  }

  /* ---------- Ingest Servers ---------- */
  function renderIngestsContent() {
    const state = app.state;
    const root = $("#ingests-content");
    if (!state || !root) return;
    const mon = state.monitoring, setup = state.setup, cfg = setup && setup.config ? setup.config : null;
    const sources = state.sources || [];
    const servers = state.servers || [];
    const sourceCards = sources.length ? sources.map((src) => {
      const ready = src.ready === true ? badge("Ready", "success") : src.ready === false ? badge("Not ready", "danger") : badge("Not measured", "neutral");
      const active = state.stream.active_source && src.obs_stream_key && state.stream.active_source === src.obs_stream_key;
      return `<article class="card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("server")}</span><h3>${esc(src.label)}</h3></div><div class="row">${active ? badge("Active source", "accent") : ""}${ready}</div></header><div class="card-body">
        <dl class="data-grid">${field("Protocol", String(src.protocol || "").toUpperCase())}${field("Source type", labelize(src.source_type))}${field("OBS server", src.obs_rtmp_server || "—", true)}${field("OBS stream key", src.obs_stream_key || "—", true)}</dl>
        <div class="endpoint-card"><span class="endpoint-label">RTMP URL (masked)</span><div class="endpoint-row"><code>${esc(src.rtmp_url || "—")}</code></div><span class="endpoint-label">SRT URL (masked)</span><div class="endpoint-row"><code>${esc(src.srt_url || "—")}</code></div></div>
        <p class="note-line">Reveal full endpoints and stream keys from Stream Sources when you need to paste them into an encoder.</p>
        <div class="card-foot"><button class="link-btn" type="button" data-page="keys">Stream Sources ${icon("chevron")}</button></div>
      </div></article>`;
    }).join("") : `<div class="card"><div class="card-body">${emptyState("server", "No ingest endpoints configured", "Complete first-run setup to create primary and optional backup ingest paths.")}</div></div>`;
    const relayTone = mon.status === "measured" ? (mon.primary_ready || mon.backup_ready ? "success" : "warning") : "warning";
    root.innerHTML = `
      ${stateBox(relayTone === "success" ? "success" : "warning", relayTone === "success" ? "check" : "alert", mon.status === "measured" ? "Relay monitoring active" : "Relay monitoring unavailable", mon.note || "No monitoring sample yet.")}
      <div class="content-grid-even">${sourceCards}</div>
    ${ingestRowsSection()}
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("layers")}</span><h3>Relay configuration</h3></div>${badge(deploymentLabel(setup), "neutral")}</header>
        <div class="card-body">
          ${cfg ? `<dl class="data-grid-3">${field("Deployment", deploymentLabel(setup))}${field("Advertised host", cfg.advertise_host || "—", true)}${field("Preferred protocol", String(cfg.preferred_protocol || "").toUpperCase())}${field("RTMP port", cfg.rtmp_port)}${field("SRT port", cfg.srt_port)}${field("SRT latency", `${cfg.srt_min_latency_ms} ms`)}${field("OBS host", cfg.obs_host || "—", true)}${field("OBS port", cfg.obs_port)}${field("Low bitrate threshold", `${cfg.low_bitrate_kbps} kbps`)}</dl>` : emptyState("setup", "Setup not completed", "Run first-run setup to configure ingest ports, host and stream keys.")}
          <p class="note-line">Path readiness and active source are measured only when the MediaMTX API is reachable from this dashboard. Remote relay monitoring is shown as unavailable instead of estimated.</p>
        </div>
      </article>
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("box")}</span><h3>Registered ingest components</h3></div><button class="link-btn" type="button" data-page="deploy">Manage in Deployment ${icon("chevron")}</button></header>
        <div class="card-body">
          ${servers.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Name</th><th>Type</th><th>Role</th><th>Address</th><th>Live status</th></tr></thead><tbody>${servers.map((sv) => `<tr><td><strong>${esc(sv.name)}</strong></td><td>${esc(sv.type || "custom")}</td><td>${esc(labelize(sv.role))}</td><td class="mono">${esc(formatHostPort(sv.host, sv.port))}</td><td>${badge("Registered only", "neutral")}</td></tr>`).join("")}</tbody></table></div>` : emptyState("box", "No components registered", "Register an encoder or ingest component in Deployment so the topology reflects your hybrid setup.")}
          ${state.servers_error ? stateBox("danger", "alert", "Server registry error", state.servers_error) : ""}
          <p class="note-line">Registry entries document components. Real online state is shown only for components that expose a probe (OBS WebSocket and local MediaMTX).</p>
        </div>
      </article>`;
  }

  /* ---------- Stream Sources (page-keys) ---------- */
  function renderKeysContent() {
    const state = app.state;
    const root = $("#keys-content");
    if (!state || !root) return;
    const sources = state.sources || [];
    const revealed = app.revealedEndpoints;
    const cards = sources.length ? sources.map((src) => {
      const visible = app.revealedVisible.has(src.id) && revealed;
      const val = (fieldKey, masked) => visible ? revealedFieldValue(revealed, src.id, fieldKey) : masked;
      const row = (label, fieldKey, masked, secret) => `<div class="endpoint-row"><span class="endpoint-label">${esc(label)}</span><code data-endpoint="${esc(src.id)}-${fieldKey}">${esc(val(fieldKey, masked) || "—")}</code><button class="btn-mini" type="button" data-copy-source="${esc(src.id)}" data-copy-field="${fieldKey}">${icon("copy")}Copy</button></div>`;
      const ready = src.ready === true ? badge("Ready", "success") : src.ready === false ? badge("Not ready", "danger") : badge("Not measured", "neutral");
      return `<article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("key")}</span><h3>${esc(src.label)}</h3></div><div class="row">${ready}<button class="btn btn-sm btn-secondary" type="button" data-toggle-source="${esc(src.id)}">${visible ? icon("eye-off") : icon("eye")}${visible ? "Hide" : "Reveal"}</button></div></header>
        <div class="card-body">
          <dl class="data-grid">${field("Protocol", String(src.protocol || "").toUpperCase())}${field("Source type", labelize(src.source_type))}</dl>
          <div class="endpoint-card">
            ${row("RTMP URL", "rtmp", src.rtmp_url, true)}
            ${row("SRT URL", "srt", src.srt_url, true)}
            ${row("OBS server", "obs-server", src.obs_rtmp_server, false)}
            ${row("OBS stream key", "obs-key", src.obs_stream_key, true)}
          </div>
          <p class="note-line">${visible ? "Full values are shown for this session only. Keep stream keys private." : "Values are masked. Reveal asks the local server to return the saved endpoints and does not store them in the browser."}</p>
        </div>
      </article>`;
    }).join("") : `<div class="card"><div class="card-body">${emptyState("key", "No stream sources yet", "Complete first-run setup to generate ingest endpoints and stream keys.")}</div></div>`;
    root.innerHTML = `
      <div class="banner banner-info">${icon("shield")}<div><strong>Secrets stay local</strong><span>Stream keys are stored by the local StreamKit server. Regular state sync snapshots always mask them.</span></div><button class="btn btn-sm btn-primary" type="button" data-page="setup">Open setup</button></div>
      <div class="stack">${cards}</div>
      <article class="card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("live")}</span><h3>Broadcast destination</h3></div></header><div class="card-body control-panel"><div class="field"><label class="field-label" for="sources-target-select">Stream target preference</label><div id="sources-target-select">${targetSelect()}</div><span class="field-hint">Synced across clients as a preference. It does not reconfigure your encoder.</span></div></div></article>`;
  }

  /* ---------- OBS Control ---------- */
  function renderObsContent() {
    const state = app.state;
    const root = $("#obs-content");
    if (!state || !root) return;
    const obs = state.obs;
    const tone = obsTone(obs);
    const scenes = obs.scenes || [];
    const sceneMarkup = scenes.length ? `<div class="scene-grid">${scenes.map((scene) => `<button class="scene-chip${scene === obs.current_scene ? " is-current" : ""} is-disabled" type="button" disabled title="Scene switching is not connected yet">${scene === obs.current_scene ? icon("check") : ""}${esc(scene)}</button>`).join("")}</div>` : emptyState("obs", "No scenes discovered", "Run an OBS connection test to read the current scene and scene list.");
    root.innerHTML = `
      <div class="content-grid">
        <article class="card">
          <header class="card-head"><div class="card-title"><span class="card-icon">${icon("obs")}</span><h3>OBS WebSocket probe</h3></div>${badge(obs.status_label || "Not checked", obsBadgeTone(obs))}</header>
          <div class="card-body">
            <div class="metric-value"><span class="status-dot status-dot-lg dot-${tone}"></span><span>${esc(obs.current_scene || (obs.status === "failed" ? "Connection failed" : "No current scene reported"))}</span></div>
            <dl class="data-grid">${field("Probe status", obs.status_label || "Not checked")}${field("obs-websocket version", obs.version || "—")}${field("Last checked", obs.checked_at ? `${fmtDateTime(obs.checked_at)} (${fmtRelative(obs.checked_at)})` : "Never")}${field("Probe freshness", obs.checked_at ? (obs.stale ? "Stale — run the test again" : "Fresh") : "No probe")}${field("Scene control", obs.control_supported ? "Supported" : "Not connected")}${field("Error code", obs.error_code || "—")}</dl>
            ${obs.status === "failed" ? stateBox("danger", "alert", "OBS connection failed", `${obs.error || "Could not connect to OBS."} ${obs.note || ""}`.trim()) : obs.stale && obs.connected ? stateBox("warning", "alert", "Last OBS check is stale", obs.note || "Run the test again to refresh scenes and connection state.") : stateBox(obs.connected ? "success" : "", "info", obs.connected ? "OBS was reachable on the last probe" : "OBS has not been checked yet", obs.note || "")}
            <div class="row"><button class="btn btn-primary" type="button" data-obs-test>${icon("refresh")}Test OBS connection</button><button class="btn btn-secondary" type="button" data-page="setup">OBS setup</button></div>
            <p class="note-line">The test uses the OBS WebSocket host, port and saved password from setup. Results sync to every connected dashboard immediately.</p>
          </div>
        </article>
        <article class="card">
          <header class="card-head"><div class="card-title"><span class="card-icon">${icon("layers")}</span><h3>Discovered scenes</h3></div>${badge(`${scenes.length} scene${scenes.length === 1 ? "" : "s"}`, "neutral")}</header>
          <div class="card-body">
            ${sceneMarkup}
            ${scenes.length ? stateBox("warning", "alert", "Live scene switching is not connected", obs.control_supported ? "" : "Scene buttons are disabled. StreamKit currently reports scenes but cannot switch OBS scenes from the dashboard.") : ""}
            <p class="note-line">BRB and Live override commands sync to all clients, but they do not switch the OBS program scene until an OBS automation transport is implemented.</p>
          </div>
        </article>
      </div>`;
  }

  /* ---------- Scene Automation ---------- */
  function renderAutomationContent() {
    const state = app.state;
    const root = $("#automation-content");
    if (!state || !root) return;
    const auto = state.automation;
    const sceneMap = auto.scene_map || {};
    const sceneRows = Object.keys(sceneMap).length
      ? `<div class="table-wrap"><table class="data"><thead><tr><th>Automation state</th><th>OBS scene</th></tr></thead><tbody>${Object.keys(sceneMap).map((key) => `<tr><td>${esc(labelize(key))}</td><td><strong>${esc(sceneMap[key])}</strong></td></tr>`).join("")}</tbody></table></div>`
      : emptyState("automation", "No scene mapping configured", "Set the live, BRB, connection-lost and reconnecting scenes in first-run setup.");
    const thresholds = auto.thresholds || {};
    root.innerHTML = `
      <div class="content-grid">
        <article class="card">
          <header class="card-head"><div class="card-title"><span class="card-icon">${icon("automation")}</span><h3>Manual override and arming</h3></div>${badge(auto.status_label || auto.status, autoBadgeTone(auto))}</header>
          <div class="card-body control-panel">
            <div class="override-status"><div><strong>${esc(auto.status_label || auto.status)}</strong><div class="control-desc">Enabled: ${auto.enabled ? "yes" : "no"} · Manual override: ${auto.manual_override ? esc(auto.manual_override.toUpperCase()) : "none"}${auto.updated_at ? ` · Updated ${esc(fmtRelative(auto.updated_at))}` : ""}</div></div>${badge(auto.status === "automatic" ? "Armed" : "Override / off", autoBadgeTone(auto))}</div>
            <div class="segmented">${cmdButton("brb", "BRB override", "warning")}${cmdButton("live", "Live override", "success")}${cmdButton("auto", "Return to auto", "secondary")}</div>
            <button class="btn btn-secondary btn-block" type="button" data-automation-toggle>Disable automation</button>
            <p class="control-desc">${esc(auto.note || "")}</p>
            ${stateBox(auto.transport_connected ? "success" : "warning", "alert", auto.transport_connected ? "OBS output transport connected" : "OBS scene output is not connected", auto.transport_connected ? "Automation commands are delivered to OBS." : "Overrides and arming state are saved and synced to all dashboards, but they do not switch the OBS scene yet.")}
            <p class="note-line">These controls require server confirmation. If another client changes state first, the server returns the latest snapshot and this page does not retry automatically.</p>
          </div>
        </article>
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("layers")}</span><h3>Scene mapping</h3></div><button class="link-btn" type="button" data-page="setup">Edit in setup ${icon("chevron")}</button></header>
            <div class="card-body">${sceneRows}<p class="note-line">Scene names come from the saved setup configuration. Edit them in first-run setup step 5.</p></div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("activity")}</span><h3>Automation thresholds</h3></div></header>
            <div class="card-body"><dl class="data-grid">${field("Low bitrate threshold", thresholds.low_bitrate_kbps !== null && thresholds.low_bitrate_kbps !== undefined ? `${thresholds.low_bitrate_kbps} kbps` : "—")}${field("Recovery delay", thresholds.recovery_delay_s !== null && thresholds.recovery_delay_s !== undefined ? `${thresholds.recovery_delay_s} s` : "—")}</dl><p class="note-line">Thresholds are saved by setup and evaluated by StreamKit reliability helpers. Editing them is not available as a live command yet.</p></div>
          </article>
        </div>
      </div>`;
  }

  /* ---------- Alerts ---------- */
  // The four illustration copies in web/ match the original design kit in
  // assets/empty-states. They are served and packaged with the dashboard.
  const alertStatePanel = (kind, title, text) =>
    `<div class="alerts-state" data-alert-state="${kind}"><img src="/alert-state-${kind}.svg" alt="" width="160" height="120"><h3>${esc(title)}</h3><p>${esc(text)}</p></div>`;

  function renderAlertsContent() {
    const root = $("#alerts-content");
    if (!root) return;
    const alerts = app.state && app.state.alerts;
    const items = alerts && Array.isArray(alerts.items) ? alerts.items : [];
    const unread = alerts ? Number(alerts.unread_count || 0) : 0;
    const shown = app.alertFilter === "unread" ? items.filter((item) => !item.acknowledged) : items;
    const auth = app.authRequired || sync.state === "auth";
    const disconnected = sync.state === "offline" || sync.state === "stale" || sync.state === "reconnecting";
    const failed = Boolean(app.alertSnapshotError || (alerts && alerts.error) || disconnected);
    const loading = !auth && (app.alertSnapshotPending || (!failed && !alerts));
    const ackAll = $("#alerts-ack-all");
    if (ackAll) ackAll.disabled = !alerts || unread <= 0 || app.alertBusy || auth || failed;
    const count = alerts ? `${unread} unread` : "Waiting for alerts";
    setText("alerts-all-label", alerts ? `All alerts (${items.length})` : "All alerts");
    setText("alerts-unread-label", alerts ? `Unread (${unread})` : "Unread");
    setText("alerts-unread-count", count);
    $$("[data-alert-filter]", $("#alerts-filters")).forEach((button) => {
      const active = button.dataset.alertFilter === app.alertFilter;
      button.classList.toggle("btn-primary", active);
      button.classList.toggle("btn-secondary", !active);
      button.setAttribute("aria-pressed", String(active));
    });
    const refresh = $("#alerts-refresh");
    if (refresh) {
      const label = app.alertSnapshotPending ? "Refreshing alerts…" : failed ? "Try again" : "Refresh alerts";
      if (refresh.textContent !== label) refresh.textContent = label;
      refresh.setAttribute("aria-disabled", String(auth || app.alertSnapshotPending));
    }
    let panel = "";
    let announcement = "";
    const list = shown.length ? `<div class="stack-sm">${shown.map((item) => {
          const tone = severityTone(item.severity);
          const time = typeof item.timestamp === "number" ? `${fmtDateTime(item.timestamp)} (${fmtRelative(item.timestamp)})` : "—";
          return `<article class="card"><div class="card-body"><div class="row-between"><div class="row">${badge(String(item.severity || "info").toUpperCase(), tone)}${item.acknowledged ? badge("Acknowledged", "neutral") : badge("Unread", "warning")}<span class="meta-chip">${icon("clock")}${esc(time)}</span></div><button class="btn btn-sm btn-secondary" type="button" data-alert-ack="${esc(item.id)}"${item.acknowledged || app.alertBusy || failed || auth ? " disabled" : ""}>${item.acknowledged ? "Acknowledged" : "Acknowledge"}</button></div><div><strong>${esc(item.message || labelize(item.type))}</strong><div class="note-line">${esc(labelize(item.type))} · id ${esc(item.id)}</div></div></div></article>`;
        }).join("")}</div>` : "";
    if (auth) {
      panel = alertStatePanel("recoverable-error", "Alerts unavailable", "Enter the dashboard token using the connection banner.");
      announcement = "Alerts unavailable. Authentication is required.";
    } else if (loading && !list) {
      panel = alertStatePanel("loading", "Loading alerts", "Getting alerts from your local server.");
      announcement = "Loading alerts.";
    } else if (failed) {
      const detail = alerts && alerts.error ? "The local alert store could not be read." : "The local server could not be reached.";
      panel = alertStatePanel("recoverable-error", "Could not load alerts", `${detail} Choose Try again to refresh.${list ? " Showing the last confirmed alerts." : ""}`);
      announcement = list ? "Could not refresh alerts. Showing the last confirmed alerts." : "Could not load alerts. Try again.";
    } else if (!list) {
      if (items.length && app.alertFilter === "unread") {
        panel = alertStatePanel("no-results", "No unread alerts", "Every alert has been acknowledged. Select All alerts to view them.");
        announcement = "No unread alerts. Every alert has been acknowledged.";
      } else {
        panel = alertStatePanel("first-use", "No alerts yet", "Operational alerts from StreamKit will appear here when reported by the local alert store.");
        announcement = "No alerts yet.";
      }
    } else {
      announcement = loading ? "Refreshing alerts. Showing the last confirmed alerts." : `${shown.length} ${app.alertFilter === "unread" ? "unread " : ""}${shown.length === 1 ? "alert" : "alerts"} shown.`;
    }
    root.setAttribute("aria-busy", String(loading));
    // Avoid replacing unchanged markup or focus on the stable filter controls.
    const markup = panel + list;
    if (app.alertMarkup !== markup) {
      const focused = document.activeElement;
      const focusedAlert = focused && root.contains(focused) ? focused.dataset.alertAck : undefined;
      root.innerHTML = markup;
      app.alertMarkup = markup;
      if (focusedAlert !== undefined) {
        const button = $$("[data-alert-ack]", root).find((item) => item.dataset.alertAck === focusedAlert && !item.disabled);
        if (button) button.focus({ preventScroll: true });
      }
    }
    // Keep the live region persistent and silent unless the result changed.
    const status = $("#alerts-announcement");
    if (status && status.textContent !== announcement) status.textContent = announcement;
  }

  /* ---------- Library pages ---------- */
  async function renderHistoryContent() {
    const root = $("#history-content");
    if (!root) return;
    root.innerHTML = `<article class="card"><div class="card-body">${emptyState("clock", "Loading session history", "Reading stored session records.")}</div></article>`;
    try {
      const data = await apiAction("/api/history?limit=50", { headers: { Accept: "application/json" } });
      const sessions = Array.isArray(data.sessions) ? data.sessions : [];
      if (!sessions.length) {
        root.innerHTML = `<article class="card"><div class="card-body">${emptyState("clock", "No session records yet", "Stored sessions will appear here once session recording is connected.")}</div></article>`;
        return;
      }
      const rows = sessions.map((session) => `<tr><td>${esc(session.title || "Untitled session")}</td><td>${esc(session.started_at)}</td><td>${esc(session.ended_at || "In progress")}</td><td>${esc(session.duration_seconds)}</td><td>${esc(session.avg_bitrate_kbps)}</td><td>${esc(session.disconnect_count ?? 0)}</td></tr>`).join("");
      root.innerHTML = `<article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("clock")}</span><h3 id="session-history-title">Session history</h3></div>${badge(sessions.length + " shown")}</header>
        <div class="card-body"><div class="table-wrap" role="region" aria-labelledby="session-history-title" tabindex="0">
          <table class="data"><thead><tr><th>Title</th><th>Started</th><th>Ended</th><th>Duration (seconds)</th><th>Average bitrate (kbps)</th><th>Disconnects</th></tr></thead><tbody>${rows}</tbody></table>
        </div></div></article>`;
    } catch (error) {
      root.innerHTML = `<article class="card"><div class="card-body">${emptyState("clock", "Session history unavailable", error.message || "The history request failed.")}</div></article>`;
    }
  }

  function renderRecordingsContent() {
    const state = app.state;
    const root = $("#recordings-content");
    if (!state || !root) return;
    const rec = state.recordings || {};
    const tone = rec.status === "available" ? "success" : rec.status === "planned" ? "accent" : "neutral";
    root.innerHTML = `<article class="card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("recordings")}</span><h3>Recording library</h3></div>${badge(labelize(rec.status || "unavailable"), tone)}</header><div class="card-body">${emptyState("recordings", "No recordings available", rec.note || "No recordings source is connected.")}<p class="note-line">No recording controls are shown because no recording backend is connected. StreamKit does not simulate recording state.</p></div></article>`;
  }

  function renderPluginsContent() {
    const state = app.state;
    const root = $("#plugins-content");
    if (!state || !root) return;
    const plugins = state.plugins || {};
    const tone = plugins.status === "available" ? "success" : plugins.status === "planned" ? "accent" : "neutral";
    root.innerHTML = `<article class="card"><header class="card-head"><div class="card-title"><span class="card-icon">${icon("plugins")}</span><h3>Extension points</h3></div>${badge(labelize(plugins.status || "planned"), tone)}</header><div class="card-body">${emptyState("plugins", "No plugins installed", plugins.note || "The plugin system is not implemented yet.")}<p class="note-line">This page reports the real plugin system status. No sample plugins or fake installation controls are shown.</p></div></article>`;
  }

  /* ---------- Deployment ---------- */
  function renderDeployContent() {
    const state = app.state;
    const root = $("#deploy-content");
    if (!state || !root) return;
    const setup = state.setup, cfg = setup && setup.config ? setup.config : null;
    const mon = state.monitoring, obs = state.obs, servers = state.servers || [];
    const health = state.health || {};
    const encoder = servers.find((sv) => sv.role === "encoder");
    const relayTone = mon.status === "measured" ? (state.stream.status === "live" || state.stream.status === "degraded" ? "success" : "warning") : "warning";
    const nodes = [
      { title: "Dashboard & API", tone: health.status === "ok" ? "success" : "danger", label: health.status === "ok" ? "Online" : "Problem", text: `This local server${health.version ? ` · v${health.version}` : ""}. Serves state snapshots, commands and events.` },
      { title: "Relay / MediaMTX", tone: relayTone, label: mon.status === "measured" ? (state.stream.status === "live" ? "Live" : state.stream.status === "degraded" ? "Backup live" : "Reachable · offline") : "Unavailable", text: mon.note || "No monitoring sample yet." },
      { title: "OBS WebSocket", tone: obsTone(obs) === "success" ? "success" : obsTone(obs) === "warning" ? "warning" : obsTone(obs) === "danger" ? "danger" : "neutral", label: obs.status_label || "Not checked", text: obs.note || "Run an OBS connection test." },
      { title: "Encoder", tone: encoder ? "accent" : "neutral", label: encoder ? "Registered" : "Not registered", text: encoder ? `${encoder.name} · ${formatHostPort(encoder.host, encoder.port)}. Registration only; no live encoder probe is available.` : "Register the encoder to document a hybrid setup. No live probe is available yet." },
    ];
    const nodeCards = nodes.map((n) => `<div class="node-card"><div class="node-card-head"><strong>${esc(n.title)}</strong>${badge(n.label, n.tone)}</div><p>${esc(n.text)}</p></div>`).join("");
    const roleOptions = ["encoder", "primary", "backup", "ingest", "monitor", "custom"].map((role) => `<option value="${role}">${labelize(role)}</option>`).join("");
    const typeOptions = ["obs", "encoder", "mediamtx", "srt", "rtmp", "custom"].map((type) => `<option value="${type}">${type.toUpperCase()}</option>`).join("");
    root.innerHTML = `
      ${stateBox("", "deploy", "No centralized StreamKit cloud account", "Each component keeps its own connection status. Clients only connect to the StreamKit server you choose to run.")}
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("layers")}</span><h3>Hybrid topology</h3></div>${badge(deploymentLabel(setup), "neutral")}</header>
        <div class="card-body"><div class="node-grid">${nodeCards}</div>
          <dl class="data-grid-3">${field("Deployment type", deploymentLabel(setup))}${field("Relay location", cfg && cfg.deployment === "local" ? "This computer" : cfg ? "Remote / VPS" : "Not configured")}${field("Stream target", state.settings.stream_target)}${field("OBS endpoint", cfg ? formatHostPort(cfg.obs_host, cfg.obs_port) : "—", true)}${field("Ingest host", cfg ? String(cfg.advertise_host || "—") : "—", true)}${field("Registered components", String(servers.length))}</dl>
          <p class="note-line">A VPS relay can run MediaMTX while OBS runs at home and this dashboard runs anywhere. Remote relay API monitoring is reported as unavailable unless the dashboard can reach it. Use token authentication and HTTPS for remote access.</p>
        </div>
      </article>
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("plus")}</span><h3>Register a component</h3></div><span class="meta-chip">Stored in local registry</span></header>
        <div class="card-body">
          <form class="form-grid-4" id="deploy-add-form">
            <label class="field"><span class="field-label">Name</span><input id="deploy-name" type="text" autocomplete="off" placeholder="Home OBS" required></label>
            <label class="field"><span class="field-label">Type</span><select id="deploy-type">${typeOptions}</select></label>
            <label class="field"><span class="field-label">Role</span><select id="deploy-role">${roleOptions}</select></label>
            <label class="field"><span class="field-label">Host</span><input id="deploy-host" type="text" autocomplete="off" spellcheck="false" placeholder="127.0.0.1" required></label>
            <label class="field"><span class="field-label">Port</span><input id="deploy-port" type="number" min="1" max="65535" step="1" placeholder="4455" required></label>
            <button class="btn btn-primary" type="submit">Register</button>
          </form>
          <p class="note-line">Registration does not establish a connection. It records the component so the topology and diagnostics can describe it.</p>
        </div>
      </article>
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("box")}</span><h3>Registered components</h3></div><span class="meta-chip">${servers.length} registered</span></header>
        <div class="card-body">
          ${state.servers_error ? stateBox("danger", "alert", "Server registry error", state.servers_error) : ""}
          ${servers.length ? `<div class="table-wrap"><table class="data"><thead><tr><th>Name</th><th>Type</th><th>Role</th><th>Address</th><th>Registered</th><th></th></tr></thead><tbody>${servers.map((sv) => `<tr><td><strong>${esc(sv.name)}</strong></td><td>${esc(sv.type || "custom")}</td><td>${esc(labelize(sv.role))}</td><td class="mono">${esc(formatHostPort(sv.host, sv.port))}</td><td class="note-line">${sv.created_at ? esc(fmtDateTime(sv.created_at)) : "—"}</td><td><button class="btn btn-sm btn-danger" type="button" data-delete-server="${esc(sv.id)}" data-server-name="${esc(sv.name)}">${icon("trash")}Remove</button></td></tr>`).join("")}</tbody></table></div>` : emptyState("box", "No components registered", "Add an encoder, relay or other component above.")}
        </div>
      </article>`;
  }

  /* ---------- StreamKit Connect ---------- */
  let connectRevision = 0;
  let connectEncoder;

  let phoneQrTimer;
  let phoneRevision = 0;

  function hidePhoneQr() {
    phoneRevision++;
    clearTimeout(phoneQrTimer);
    const canvas = $("#phone-qr");
    if (canvas) {
      canvas.width = 0;
      canvas.hidden = true;
      $("#phone-show").textContent = "Show private QR";
    }
  }

  function showPhoneQr(url) {
    const qr = qrcodegen.QrCode.encodeText(url, qrcodegen.QrCode.Ecc.MEDIUM);
    const canvas = $("#phone-qr");
    const scale = 6;
    canvas.width = canvas.height = (qr.size + 8) * scale;
    const context = canvas.getContext("2d");
    context.fillStyle = "white";
    context.fillRect(0, 0, canvas.width, canvas.height);
    context.fillStyle = "black";
    for (let y = 0; y < qr.size; y++) {
      for (let x = 0; x < qr.size; x++) {
        if (qr.getModule(x, y)) context.fillRect((x + 4) * scale, (y + 4) * scale, scale, scale);
      }
    }
    canvas.hidden = false;
    $("#phone-show").textContent = "Hide QR now";
    phoneQrTimer = window.setTimeout(hidePhoneQr, 45000);
  }

  function phoneSetup(data, lan) {
    const root = $("#connect-result");
    const hosts = data.phone_hosts || [];
    if (!hosts.length || !lan.encoder) {
      root.innerHTML = '<p>Choose a local relay on your OBS computer and connect to Wi-Fi or a private VPN. Keep the default relay listener, then recheck.</p><div><button class="btn btn-primary" type="button" data-page="setup">Open setup</button></div>';
      return;
    }
    const enc = lan.encoder;
    root.innerHTML = `
      <article class="card connect-primary"><div class="card-body">
        <h3>1. Prepare your OBS computer</h3>
        <p>Use the same trusted Wi-Fi or connect both devices to a private VPN. No public IP check or port forwarding is required.</p>
        <label class="setup-field">PC address reachable from the phone
          <select id="phone-host">${hosts.map((host) => `<option value="${esc(host)}"${host === enc.host ? " selected" : ""}>${esc(host)}</option>`).join("")}</select>
        </label>
        ${data.synthetic_demo ? '<p class="note-line">Demo only. On your PC you can restrict the relay to one phone address.</p>' : `
        <form id="phone-relay" class="form-row">
          <label class="field">Phone Wi-Fi or VPN IP<input id="phone-ip" type="text" autocomplete="off" placeholder="Phone address" required maxlength="45"></label>
          <button type="submit" class="btn btn-secondary">Download private relay config</button>
        </form>
        <p class="note-line">Start MediaMTX with the downloaded mediamtx.yml. Only this phone IP can publish, only this PC can read. RTMP is off. Keep the file private and regenerate it if the phone IP changes.</p>`}
      </div></article>
      <article class="card"><div class="card-body">
        <h3>2. Send from IRL Pro</h3>
        <p>Create an SRT connection in caller mode on UDP ${esc(enc.srt_port)}. Use the full URL or enter the PC address, port and stream ID separately. Leave SRTLA bonding off.</p>
        <p class="note-line">These actions include your stream key. Scan privately with an offline reader and paste the text in IRL Pro. The QR hides after 45 seconds. The key stays valid.</p>
        <div class="row"><button id="phone-show" class="btn btn-primary" type="button" data-phone-action="qr">Show private QR</button>
          <button class="btn btn-secondary" type="button" data-phone-action="srt">Copy SRT URL</button>
          <button class="btn btn-secondary" type="button" data-phone-action="id">Copy stream ID</button></div>
        <canvas id="phone-qr" hidden role="img" aria-label="Private SRT publish URL with stream key"></canvas>
      </div></article>
      <article class="card"><div class="card-body">
        <h3>3. Add a Media Source in OBS</h3>
        <p>Start the phone stream. In OBS, add a Media Source, clear Local File and paste the local read URL into Input. Keep it private. Check picture and audio in the preview.</p>
        <div class="row"><button class="btn btn-secondary" type="button" data-phone-action="obs">Copy OBS input</button></div>
        <p>Choose your destination in OBS → Settings → Stream. Only OBS needs your platform credentials. Start Streaming when ready.</p>
      </div></article>`;
    $("#phone-host").addEventListener("change", hidePhoneQr);
    const form = $("#phone-relay");
    if (form) form.addEventListener("submit", async (event) => {
      event.preventDefault();
      try {
        const file = await setupRequest("/api/setup/phone-relay", { method: "POST", body: { phone_ip: $("#phone-ip").value } });
        if (form.isConnected && app.page === "connect") {
          downloadSetupText(file.filename, file.yaml, "text/yaml");
          setText("connect-message", "Private config downloaded. Start MediaMTX with this file.");
        }
      } catch (error) { setText("connect-message", error.message); }
    });
    root.querySelectorAll("[data-phone-action]").forEach((button) => {
      button.addEventListener("click", async () => {
        const action = button.dataset.phoneAction;
        const closing = action === "qr" && !$("#phone-qr").hidden;
        hidePhoneQr();
        if (closing) return;
        const revision = phoneRevision;
        button.disabled = true;
        try {
          const result = await apiAction("/api/setup/reveal", { method: "POST", action: "setup:write", body: { field: "ingest" } });
          if (revision !== phoneRevision || !button.isConnected || document.hidden) return;
          const primary = result.endpoints.primary;
          if (primary.srt_port !== enc.srt_port || primary.srt_latency_ms !== enc.srt_latency_ms) {
            throw new Error("Setup changed. Recheck before continuing.");
          }
          const key = primary.obs_stream_key;
          const publish = "srt://" + formatHostPort($("#phone-host").value, enc.srt_port)
            + "?streamid=publish:" + key + "&latency=" + enc.srt_latency_ms;
          if (action === "qr") { showPhoneQr(publish); return; }
          const read = "srt://127.0.0.1:" + enc.srt_port + "?streamid=read:" + key;
          const value = action === "obs" ? read : action === "id" ? "publish:" + key : publish;
          flashButton(button, await copyText(value) ? "Copied!" : "Copy failed");
        } catch (error) { toast(error.message, "danger", 4000); }
        finally { button.disabled = false; }
      });
    });
  }

  function connectCard(mode, primary) {
    const tone = { available: "success", needs_setup: "warning", unavailable: "danger" }[mode.status];
    const urls = primary && mode.encoder ? ["srt", "rtmp"].map((kind) => `
      <div class="connect-endpoint">
        <strong>${kind.toUpperCase()}</strong><code>${esc(mode.encoder[kind + "_url"])}</code>
        <button type="button" class="btn btn-secondary" data-connect-copy="${kind}" aria-describedby="connect-key-note">Copy ${kind.toUpperCase()} URL</button>
      </div>`).join("") : "";
    return `<article class="card${primary ? " connect-primary" : ""}"><div class="card-body">
      ${primary ? '<span class="kicker">Connection for this setup</span>' : ""}
      <div class="connect-heading"><h3>${esc(mode.label)}</h3>${badge(labelize(mode.status), tone)}</div>
      <p>${esc(mode.reason)}</p>
      ${urls ? '<p class="note-line" id="connect-key-note">The key is hidden here. Copying includes the full stream key. Only paste it into your encoder.</p>' : ""}
      ${urls}
    </div></article>`;
  }

  function updateBackupPlan() {
    const result = $("#plan-result");
    const inputs = ["mobile", "down", "up", "send", "output"].map((id) => $("#plan-" + id));
    const invalid = inputs.find((input) => !input.validity.valid);
    if (invalid) {
      result.textContent = invalid.validity.valueMissing && !invalid.validity.badInput
        ? "Enter all three speeds and both stream rates in Mbps. Use 0 for an unavailable link."
        : invalid.labels[0].textContent.trim() + " — " + invalid.validationMessage;
      return;
    }
    const [mobile, down, up, send, output] = inputs.map((input) => input.valueAsNumber);
    // Compare integer kbps to avoid rounding an insufficient connection up.
    const budget = (speed) => Math.floor(speed * 750);
    const rate = (mbps) => Math.ceil(mbps * 1000);
    const issues = [];
    if (rate(send) > budget(mobile)) {
      issues.push("Phone upload is low. Lower the IRL Pro rate or try another mobile network before relying on backup.");
    }
    if (rate(send) > budget(down)) {
      issues.push("Home download is low. Lower the incoming rate or move OBS to a faster connection.");
    }
    if (rate(output) > budget(up)) {
      issues.push("Home upload is low. Lower the OBS rate, move OBS or bypass home without local scenes.");
    }
    const summary = "Phone budget " + budget(mobile) + " kbps · Home receive " + budget(down)
      + " kbps · OBS output " + budget(up) + " kbps";
    result.textContent = [summary, ...issues].join("\n") + (issues.length ? "" :
      "\nBoth rates fit the estimate. Preview in OBS and test each phone link separately before going live.");
  }

  async function loadConnect(probe = false) {
    hidePhoneQr();
    const revision = ++connectRevision;
    const root = $("#connect-result");
    const scenario = $("#connect-scenario").value;
    const planning = scenario === "srtla";
    $("#backup-plan").hidden = !planning;
    $("#connect-refresh").hidden = planning;
    $(".connect-probe").hidden = planning || scenario === "phone";
    const message = $("#connect-message");
    connectEncoder = null;
    root.replaceChildren();
    if (planning) {
      message.textContent = "";
      updateBackupPlan();
      return;
    }
    message.textContent = probe ? "Checking public IP…" : "Checking local connections…";
    $("#connect-probe").disabled = true;
    try {
      const route = probe ? "/api/connect/public-ip" : "/api/connect";
      const options = probe ? { method: "POST", action: "connect:probe" } : {};
      const data = await apiAction(route + "?scenario=" + encodeURIComponent(scenario === "phone" ? "lan" : scenario), options);
      if (revision !== connectRevision || app.page !== "connect") return;
      const ip = data.detected.public_ip;
      message.textContent = ip.status === "ok"
        ? `Public IP ${ip.address}. This does not confirm that incoming connections work.`
        : ip.status === "unavailable" ? "Public IP lookup failed. You can still use the local checks."
        : "Local checks only. Internet reachability is unverified.";
      if (data.synthetic_demo) {
        $("#connect-privacy").textContent = "This demo uses sample addresses. No network lookup is performed.";
        $("#connect-probe").textContent = "Simulate IP check";
      }
      if (!data.configured) {
        root.innerHTML = `<div class="row"><p>Save your ingest settings to get encoder addresses.</p>
          <button class="btn btn-primary" type="button" data-page="setup">Open setup</button></div>`;
        return;
      }
      if (scenario === "phone") {
        phoneSetup(data, data.modes.find((mode) => mode.mode === "lan"));
        return;
      }
      // A PC-only fallback is unusable on a phone. Show the Wi-Fi limitation instead.
      const selected = scenario === "lan" ? "lan" : data.recommended;
      const best = data.modes.find((mode) => mode.mode === selected);
      const others = data.modes.filter((mode) => mode !== best);
      connectEncoder = best.encoder;
      root.innerHTML = `${connectCard(best, true)}
        <div class="connect-modes">${others.map((mode) => connectCard(mode, false)).join("")}</div>`;
    } catch (err) {
      if (revision === connectRevision) message.textContent = err.message || "Connection check failed. Try Recheck.";
    } finally {
      if (revision === connectRevision) $("#connect-probe").disabled = false;
    }
  }

  async function copyConnectUrl(event) {
    const button = event.target.closest("[data-connect-copy]");
    if (!button || !connectEncoder || button.disabled) return;
    const encoder = connectEncoder;
    const kind = button.dataset.connectCopy;
    button.disabled = true;
    try {
      const data = await apiAction("/api/setup/reveal", { method: "POST", action: "setup:write", body: { field: "ingest" } });
      if (app.page !== "connect" || encoder !== connectEncoder) return;
      const primary = data.endpoints.primary;
      const source = new URL(primary[kind + "_url"]);
      const destination = new URL(encoder[kind + "_url"]);
      if (source.port !== destination.port || primary.srt_latency_ms !== encoder.srt_latency_ms) {
        throw new Error("Setup changed. Recheck before copying.");
      }
      source.hostname = destination.hostname;
      if (source.hostname !== destination.hostname || !await copyText(source.href)) {
        throw new Error("Copy failed. Check clipboard permissions and try again.");
      }
      flashButton(button, "Copied!");
      setText("connect-message", "Copied the full " + kind.toUpperCase() + " URL with your stream key.");
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Could not copy the encoder URL.", "danger", 4200);
    } finally {
      button.disabled = false;
    }
  }

  /* ---------- Diagnostics ---------- */
  function renderDiagnosticsContent() {
    const state = app.state;
    const root = $("#diagnostics-content");
    if (!state || !root) return;
    const health = state.health || {}, syncInfo = state.sync || {}, setup = state.setup;
    const healthOk = health.status === "ok";
    root.innerHTML = `
      <div class="content-grid">
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("diagnostics")}</span><h3>Server health</h3></div>${badge(healthOk ? "Healthy" : (health.status || "Error"), healthOk ? "success" : "danger")}</header>
            <div class="card-body">
              ${healthOk ? `<dl class="data-grid-3">${field("StreamKit version", health.version || "unknown")}${field("Python", health.python_version || "unknown")}${field("PID", health.pid)}${field("Server uptime", fmtDuration(health.uptime_seconds))}${field("Platform", health.platform || "unknown")}${field("Disk total", fmtBytes(health.disk && health.disk.total_bytes))}${field("Disk free", fmtBytes(health.disk && health.disk.free_bytes))}${field("Disk used", fmtBytes(health.disk && health.disk.used_bytes))}${field("Disk path", (health.disk && health.disk.path) || "—", true)}</dl>` : stateBox("danger", "alert", "Health check unavailable", health.error || "The local health provider failed.")}
            </div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("activity")}</span><h3>Report export</h3></div></header>
            <div class="card-body control-panel">
              <p class="note-line">Reports are generated by the local server. Diagnostic reports and safe exports never contain passwords or stream keys. The MediaMTX config does contain stream keys; keep it private.</p>
              <div class="row"><button class="btn btn-secondary" type="button" id="diag-download-report">${icon("arrow-down")}Diagnostic report</button><button class="btn btn-secondary" type="button" id="diag-download-export">${icon("arrow-down")}Safe setup export</button><button class="btn btn-secondary" type="button" id="diag-download-relay">${icon("arrow-down")}MediaMTX config</button></div>
            </div>
          </article>
        </div>
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("wifi")}</span><h3>Synchronization</h3></div>${badge(SYNC_LABELS[sync.state] || sync.state, sync.state === "online" ? "success" : sync.state === "auth" || sync.state === "offline" ? "danger" : "warning")}</header>
            <div class="card-body"><dl class="data-grid">${field("Authoritative source", state.authoritative || "streamkit-local-server", true)}${field("Transport", String(syncInfo.transport || "sse").toUpperCase())}${field("Events path", syncInfo.events_path || "/api/events", true)}${field("State revision", state.revision)}${field("Heartbeat interval", `${syncInfo.heartbeat_seconds || "—"} s`)}${field("Snapshot generated", fmtDateTime(state.generated_at))}${field("Last SSE message", sync.lastMessageAt ? fmtRelative(sync.lastMessageAt / 1000) : "None yet")}${field("Reconnect attempts", sync.attempt)}</dl><p class="note-line">Snapshots carry the full state. Incremental events carry a revision; older or duplicate revisions are ignored. On reconnect the client asks for events since its current revision, and receives a fresh snapshot if history is insufficient.</p></div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("setup")}</span><h3>Setup summary</h3></div>${badge(setup && setup.configured ? "Configured" : "Not configured", setup && setup.configured ? "success" : "warning")}</header>
            <div class="card-body">
              <dl class="data-grid">${field("Deployment", deploymentLabel(setup))}${field("Verification", cfgOrDash(setup, "last_verification_status"))}${field("Verified at", cfgOrDash(setup, "verified_at") !== "—" ? fmtDateTime(setup.config.verified_at) : "—")}${field("Setup error", state.setup_error || "None")}</dl>
              <p class="note-line">Version ${esc(health.version || "unknown")} · Process ${esc(health.pid || "—")}</p>
            </div>
          </article>
        </div>
      </div>`;
  }
  function cfgOrDash(setup, key) {
    if (!setup || !setup.config) return "—";
    const value = setup.config[key];
    return value === null || value === undefined || value === "" ? "—" : value;
  }

  /* ---------- Settings ---------- */
  const simulatedMutedIngests = new Set();
function ingestList() {
  const raw = app.state && app.state.settings && Array.isArray(app.state.settings.ingests) ? app.state.settings.ingests : [];
  return [0, 1, 2].map((index) => {
    const item = raw[index] || {};
    return { id: item.id || 'ingest-' + (index + 1), name: item.name || 'Ingest ' + (index + 1), configured: Boolean(item.configured), masked_url: item.masked_url || '' };
  });
}
function ingestSettingsSection() {
  const rows = ingestList().map((item, index) => {
    const number = index + 1;
    const saved = item.configured ? '<span class="note-line">Saved URL: ' + esc(item.masked_url) + '. Leave blank to keep it.</span>' : '<span class="note-line">Not configured</span>';
    const clear = item.configured ? '<label class="check-row"><input type="checkbox" name="clear-' + number + '"> Clear saved URL</label>' : '';
    return '<fieldset class="ingest-setting"><legend>' + esc(item.name) + '</legend><label>Name<input type="text" name="name-' + number + '" value="' + esc(item.name) + '" maxlength="80" required></label><label>URL<input type="password" name="url-' + number + '" value="" maxlength="2048" autocomplete="off" placeholder="rtmp://host/live/key or srt://host:port"></label>' + saved + clear + '</fieldset>';
  }).join('');
  return '<section class="card" id="ingest-settings"><header class="card-head"><div class="card-title"><span class="card-icon">' + icon('server') + '</span><h3>Ingest settings</h3></div></header><div class="card-body"><p class="note-line">Configure up to three ingest endpoints. Saved URLs are masked in dashboard state and are not shown again.</p><form id="ingest-settings-form" novalidate><div class="ingest-settings-grid">' + rows + '</div><div id="ingest-settings-error" class="form-error" role="alert" hidden></div><div class="row"><button class="btn btn-primary" type="submit">Save ingest settings</button></div></form></div></section>';
}
function ingestRowsSection() {
  const rows = ingestList().map((item) => {
    const muted = simulatedMutedIngests.has(item.id);
    const status = item.configured ? (muted ? 'Muted (simulation)' : 'Configured') : 'Not configured';
    const disabled = item.configured ? '' : ' disabled aria-disabled="true" title="Configure this ingest in Settings first"';
    return '<tr><td><strong>' + esc(item.name) + '</strong></td><td>' + esc(status) + '</td><td class="mono">' + esc(item.configured ? item.masked_url : 'Not configured') + '</td><td><div class="row"><button class="btn btn-sm btn-secondary" type="button" data-ingest-mute="' + esc(item.id) + '"' + disabled + '>' + (muted ? 'Unmute' : 'Mute') + '</button><button class="btn btn-sm btn-secondary" type="button" data-ingest-fix="' + esc(item.id) + '"' + disabled + '>Fix</button><button class="btn btn-sm btn-primary" type="button" data-page="settings">Configure</button></div></td></tr>';
  }).join('');
  return '<section class="card"><header class="card-head"><div class="card-title"><span class="card-icon">' + icon('server') + '</span><h3>Configured ingests</h3></div></header><div class="card-body"><p class="note-line">Mute and Fix are local simulation controls only. They do not control OBS or an ingest server. Configure a URL in Settings to enable them.</p><div class="table-wrap"><table class="data"><thead><tr><th>Name</th><th>Status</th><th>URL</th><th>Actions</th></tr></thead><tbody>' + rows + '</tbody></table></div></div></section>';
}
function renderSettingsContent() {
    const state = app.state;
    const root = $("#settings-content");
    if (!state || !root) return;
    const auto = state.automation, settings = state.settings, health = state.health || {};
    const secure = location.protocol === "https:";
    const hasToken = Boolean(authToken);
    root.innerHTML = `
      <div class="content-grid">
        <div class="stack">
      ${ingestSettingsSection()}
      <article class="card">
        <header class="card-head"><div class="card-title"><span class="card-icon">${icon("settings")}</span><h3>Synced preferences</h3></div><span class="meta-chip">Confirmed by server · rev ${state.revision}</span></header>
            <div class="card-body">
              <div class="setting-row"><div class="setting-main"><strong>Stream target preference</strong><span>Shared label for the destination you stream to. This does not reconfigure your encoder.</span></div><div class="setting-control">${targetSelect()}</div></div>
              <div class="setting-row"><div class="setting-main"><strong>Automation</strong><span>${esc(auto.status_label || auto.status)} · ${auto.enabled ? "enabled" : "disabled"}${auto.manual_override ? ` · manual override ${esc(auto.manual_override.toUpperCase())}` : ""}</span></div><div class="setting-control row"><button class="btn btn-sm btn-secondary" type="button" data-page="automation">Manage automation</button></div></div>
              <div class="setting-row"><div class="setting-main"><strong>Recordings &amp; plugins</strong><span>These modules report unavailable or planned status until a real backend exists.</span></div><div class="setting-control row"><button class="btn btn-sm btn-secondary" type="button" data-page="recordings">Recordings</button><button class="btn btn-sm btn-secondary" type="button" data-page="plugins">Plugins</button></div></div>
            </div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("shield")}</span><h3>Connection security</h3></div>${badge(secure ? "Encrypted transport" : "Unencrypted transport", secure ? "success" : "warning")}</header>
            <div class="card-body">
              <div class="setting-row"><div class="setting-main"><strong>Transport</strong><span>${secure ? "This page is loaded over HTTPS. Tokens and state are encrypted in transit." : "This page uses HTTP. On loopback this stays on your computer. For remote or LAN access, enable TLS with --tls-cert and --tls-key or a TLS tunnel."}</span></div>${badge(location.protocol.replace(":", "").toUpperCase(), secure ? "success" : "warning")}</div>
              <div class="setting-row"><div class="setting-main"><strong>Dashboard token</strong><span>${hasToken ? "A token is stored for this browser session and sent as a Bearer token." : "No token stored in this browser session. The server requires STREAMKIT_DASHBOARD_TOKEN for non-loopback binding."} Tokens are configured with the server environment variable, never in synced state.</span></div><div class="setting-control row"><button class="btn btn-sm btn-secondary" type="button" id="settings-token-btn">${hasToken ? "Change token" : "Enter token"}</button>${hasToken ? `<button class="btn btn-sm btn-secondary" type="button" id="settings-forget-token">Forget</button>` : ""}</div></div>
              <div class="setting-row"><div class="setting-main"><strong>Remote access</strong><span>The server refuses non-loopback binding without a token of at least 16 characters and warns when TLS is not enabled.</span></div>${badge("Token protected", "neutral")}</div>
            </div>
          </article>
        </div>
        <div class="stack">
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("help")}</span><h3>Interface &amp; shortcuts</h3></div></header>
            <div class="card-body"><div class="setting-row"><div class="setting-main"><strong>Keyboard shortcuts</strong><span>B BRB, L Live, A automatic, G overview, R refresh, ? help.</span></div><div class="setting-control"><button class="btn btn-sm btn-secondary" type="button" id="settings-shortcuts-btn">View shortcuts</button></div></div><div class="setting-row"><div class="setting-main"><strong>Setup</strong><span>${state.setup && state.setup.configured ? "Setup is saved on this server." : "First-run setup is not complete."}</span></div><div class="setting-control"><button class="btn btn-sm btn-secondary" type="button" data-page="setup">Open setup</button></div></div></div>
          </article>
          <article class="card">
            <header class="card-head"><div class="card-title"><span class="card-icon">${icon("server")}</span><h3>Local server</h3></div>${badge(`v${health.version || "unknown"}`, "neutral")}</header>
            <div class="card-body">
              <dl class="data-grid">${field("Server uptime", fmtDuration(health.uptime_seconds))}${field("State revision", state.revision)}${field("Deployment", deploymentLabel(state.setup))}${field("PID", health.pid || "—")}</dl>
              <p class="note-line">Shutting down stops the dashboard server and all connected clients lose sync until it is started again.</p>
              <div class="row"><button class="btn btn-danger" type="button" id="settings-shutdown-btn">${icon("power")}Shutdown server</button><button class="btn btn-secondary" type="button" data-page="diagnostics">Open diagnostics</button></div>
            </div>
          </article>
        </div>
      </div>`;
  }

  /* ---------- Active page rendering and navigation ---------- */
  function renderActivePage() {
    if (!app.state && app.page !== "alerts") return;
    switch (app.page) {
      case "overview": renderOverview(); break;
      case "live": renderLiveContent(); break;
      case "network": renderNetworkContent(); break;
      case "ingests": renderIngestsContent(); break;
      case "keys": renderKeysContent(); break;
      case "obs": renderObsContent(); break;
      case "automation": renderAutomationContent(); break;
      case "alerts": renderAlertsContent(); break;
      case "recordings": renderRecordingsContent(); break;
      case "history": renderHistoryContent(); break;
      case "plugins": renderPluginsContent(); break;
      case "deploy": renderDeployContent(); break;
      case "diagnostics": renderDiagnosticsContent(); break;
      case "settings": renderSettingsContent(); break;
      default: break;
    }
    updateChartMeta("bitrate-meta");
  }

  function renderAll() {
    updateChrome();
    if (app.state || app.page === "alerts") renderActivePage();
    syncCommandButtons();
    if (!$("#mobile-sheet").hidden) renderMobileSheet();
    window.requestAnimationFrame(() => drawAllCharts());
  }

  function closeSidebar() {
    $("#sidebar").classList.remove("open");
    $("#sidebar-scrim").hidden = true;
    $("#hamburger").setAttribute("aria-expanded", "false");
  }

  function openSidebar() {
    $("#sidebar").classList.add("open");
    $("#sidebar-scrim").hidden = false;
    $("#hamburger").setAttribute("aria-expanded", "true");
  }

  function closeMobileSheet() {
    $("#mobile-sheet").hidden = true;
    $("#dock-sheet-toggle").setAttribute("aria-expanded", "false");
  }

  function openMobileSheet() {
    renderMobileSheet();
    $("#mobile-sheet").hidden = false;
    $("#dock-sheet-toggle").setAttribute("aria-expanded", "true");
  }

  function showPage(name, options = {}) {
    const page = PAGES[name] ? name : "overview";
    if (app.page === "connect") hidePhoneQr();
    app.page = page;
    $$(".page").forEach((section) => { section.hidden = section.id !== `page-${page}`; });
    $$(".nav-link").forEach((btn) => {
      const active = btn.dataset.page === page;
      btn.classList.toggle("active", active);
      if (active) btn.setAttribute("aria-current", "page"); else btn.removeAttribute("aria-current");
    });
    const meta = PAGES[page];
    setText("topbar-title", meta.title);
    setText("topbar-kicker", meta.kicker);
    document.title = `${meta.title} · StreamKit`;
    if (options.updateHash !== false) {
      try { window.history.replaceState(null, "", `#${page}`); } catch (err) { /* ignore */ }
    }
    closeSidebar();
    closeMobileSheet();
    if (page === "setup" && !setupState.loaded) loadSetup();
    if (page === "overlays") queueOverlayPreview();
    if (page === "connect") loadConnect();
    renderActivePage();
    syncCommandButtons();
    window.scrollTo({ top: 0, behavior: "auto" });
    window.requestAnimationFrame(() => drawAllCharts());
  }

  /* ---------- OBS overlay editor ---------- */
  const overlayDefaults = { brb: "Be right back", offline: "Stream offline", lowbitrate: "Low Bitrate" };
  let overlayTimer;
  let overlayRevision = 0;
  let currentOverlay;

  function updateConnectionOverlay() {
    const mode = $("#connection-overlay-mode").value;
    const tokenInput = $("#connection-overlay-token");
    const overlayToken = tokenInput ? tokenInput.value.trim() : "";
    const url = new URL("/connection-overlay.html", window.location.origin);
    url.searchParams.set("mode", mode);
    if (overlayToken) url.hash = "token=" + encodeURIComponent(overlayToken);
    $("#connection-overlay-url").value = url.href;
    const previewUrl = new URL("/connection-overlay.html", window.location.origin);
    previewUrl.search = url.search;
    previewUrl.searchParams.set("preview", $("#connection-overlay-preview-state").value);
    $("#connection-overlay-preview").src = previewUrl.href;
  }

  async function copyConnectionOverlay() {
    const field = $("#connection-overlay-url");
    if (await copyText(field.value)) {
      setText("connection-overlay-status", "URL copied. Paste it into the OBS Browser source.");
    } else {
      field.select();
      setText("connection-overlay-status", "Select and copy the URL to paste it into OBS.");
    }
  }

  function queueOverlayPreview(event) {
    const form = $("#overlay-form");
    const { kind, text, background, canvas } = form.elements;
    if (event && event.target === kind) {
      background.value = kind.value === "lowbitrate" ? "transparent" : "dark";
    }
    const revision = ++overlayRevision;
    const portrait = canvas.value === "portrait";
    const preview = $("#overlay-preview");
    const button = $("#overlay-download");
    text.placeholder = overlayDefaults[kind.value];
    preview.classList.toggle("is-portrait", portrait);
    setText("overlay-dimensions", portrait ? "1080 by 1920" : "1920 by 1080");
    currentOverlay = null;
    button.disabled = true;
    window.clearTimeout(overlayTimer);
    const options = { kind: kind.value, text: text.value, background: background.value };
    overlayTimer = window.setTimeout(async () => {
      try {
        const data = await apiAction("/api/overlay", { method: "POST", action: "overlay:render", body: options });
        if (revision !== overlayRevision) return;
        preview.srcdoc = data.html;
        currentOverlay = { html: data.html, filename: `streamkit-${options.kind}.html` };
        button.disabled = false;
        setText("overlay-status", "");
      } catch (error) {
        if (revision !== overlayRevision) return;
        preview.srcdoc = "";
        setText("overlay-status", error.message);
      }
    }, 140);
  }

  function downloadOverlay(event) {
    event.preventDefault();
    if (!currentOverlay) return;
    const url = URL.createObjectURL(new Blob([currentOverlay.html], { type: "text/html;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = currentOverlay.filename;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    setText("overlay-status", "Download started. Choose the saved file in OBS.");
  }

  /* ---------- Setup wizard (first-run setup page) ---------- */
  const SETUP_STEP_KEYS = ["deployment", "source", "ingest", "obs", "automation", "verify"];
  const SETUP_TAB_LABELS = ["Deployment", "Source", "Ingest", "OBS", "Automation", "Verify"];
  const setupState = { loaded: false, payload: null, step: 0, scenes: [], verification: null, busy: false, revealed: null };
  let setupStatusTimer = 0;

  function setupShowError(message) {
    const el = $("#setup-error");
    if (!el) return;
    if (!message) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false;
    el.textContent = message;
    el.scrollIntoView({ block: "nearest" });
  }

  function setupShowStatus(message) {
    const el = $("#setup-status");
    if (!el) return;
    if (!message) { el.hidden = true; el.textContent = ""; return; }
    el.hidden = false;
    el.textContent = message;
    window.clearTimeout(setupStatusTimer);
    setupStatusTimer = window.setTimeout(() => { el.hidden = true; el.textContent = ""; }, 5000);
  }

  async function setupRequest(url, options = {}) {
    const method = options.method || "GET";
    const headers = authHeaders();
    const opts = { method, headers, cache: "no-store" };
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
    try { data = await res.json(); } catch (err) { data = null; }
    if (res.status === 401) {
      handleUnauthorized();
      const error = new Error("Authentication required");
      error.status = 401;
      throw error;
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
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(bytes);
    else for (let i = 0; i < bytes.length; i += 1) bytes[i] = Math.floor(Math.random() * 256);
    return prefix + "-" + Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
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
    if (!Number.isFinite(value) || (opts.integer && !Number.isInteger(value))) throw new Error(label + " must be " + (opts.integer ? "a whole number." : "a number."));
    if (opts.min !== undefined && value < opts.min) throw new Error(label + " must be at least " + opts.min + ".");
    if (opts.positive && value <= 0) throw new Error(label + " must be greater than 0.");
    return value;
  }

  function renderSetupOptions() {
    if (!setupState.payload) return;
    const config = setupState.payload.config;
    const options = setupState.payload.options || {};
    $("#setup-deployments").innerHTML = (options.deployments || []).map((item) => `
      <label class="setup-option"><input type="radio" name="setup-deployment" value="${esc(item.key)}"${item.key === config.deployment ? " checked" : ""}>
      <span><span class="setup-option-title">${esc(item.label)}</span><span class="setup-option-desc">${esc(item.description)}</span><span class="setup-option-guide">Guide: ${esc(item.guide || "")}</span></span></label>`).join("");
    $("#setup-sources").innerHTML = (options.sources || []).map((item) => `
      <label class="setup-option"><input type="radio" name="setup-source" value="${esc(item.key)}"${item.key === config.source ? " checked" : ""}>
      <span><span class="setup-option-title">${esc(item.label)}</span><span class="setup-option-desc">${esc(item.description)}</span><span class="setup-option-guide">Guide: ${esc(item.guide || "")}</span></span></label>`).join("");
  }

  function renderSetupProgress() {
    if (!setupState.payload) return;
    const progress = setupState.payload.progress;
    $("#setup-progress-text").textContent = progress.completed + " of " + progress.total + " steps complete" + (setupState.payload.config.verified_at ? " · verified" : "");
    $("#setup-progress-bar").style.width = progress.percent + "%";
  }

  function renderSetupTabs() {
    if (!setupState.payload) return;
    const steps = setupState.payload.progress.steps || [];
    $("#setup-tabs").innerHTML = steps.map((step, i) => {
      const active = i === setupState.step;
      const label = SETUP_TAB_LABELS[i] || step.title;
      return `<button type="button" role="tab" id="setup-tab-${i}" aria-controls="setup-panel-${i}"
        aria-selected="${active}" tabindex="${active ? 0 : -1}"
        class="setup-tab${active ? " active" : ""}${step.complete ? " done" : ""}"
        data-setup-step="${i}" title="${esc(step.title)}"><span class="setup-tab-dot" aria-hidden="true"></span>${i + 1}. ${esc(label)}</button>`;
    }).join("");
  }

  function renderSetupPanel() {
    $$("[data-setup-panel]").forEach((panel) => { panel.hidden = Number(panel.dataset.setupPanel) !== setupState.step; });
    $("#setup-back").hidden = setupState.step === 0;
    const next = $("#setup-next");
    next.hidden = setupState.step === 5;
    next.textContent = setupState.step === 4 ? "Save & go to verify" : "Save & next";
  }

  function renderSetupDatalist() {
    $("#setup-scene-options").innerHTML = setupState.scenes.map((scene) => `<option value="${esc(scene)}"></option>`).join("");
  }

  function refreshSetupSecretHints() {
    if (!setupState.payload) return;
    const c = setupState.payload.config;
    $("#setup-stream-key").placeholder = c.stream_key_configured ? "Saved: " + c.stream_key_masked + " (leave blank to keep)" : "Enter a stream key (leave blank for default)";
    $("#setup-stream-key-note").textContent = c.stream_key_configured ? "Saved key: " + c.stream_key_masked + ". Enter a new value only to replace it." : "No key saved yet. Leave blank to use the default path name 'main'.";
    $("#setup-backup-key").placeholder = c.backup_stream_key_masked ? "Saved: " + c.backup_stream_key_masked + " (leave blank to keep)" : "Backup stream key (leave blank to generate)";
    $("#setup-obs-password").placeholder = c.obs_password_configured ? "Saved password is set (leave blank to keep)" : "No password saved";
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
    $("#setup-tunnel-monitoring").checked = Boolean(c.tunnel_monitoring);
    $("#setup-tunnel-api-port").value = c.tunnel_api_port ?? "";
    $("#setup-obs-host").value = c.obs_host;
    $("#setup-obs-port").value = c.obs_port;
    $("#setup-obs-tls").checked = Boolean(c.obs_tls);
    $("#setup-obs-control").checked = Boolean(c.obs_control_enabled);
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
      tunnelMonitoring: $("#setup-tunnel-monitoring").checked,
      tunnelApiPort: $("#setup-tunnel-api-port").value.trim(),
      obsHost: $("#setup-obs-host").value.trim(),
      obsPort: $("#setup-obs-port").value.trim(),
      obsTls: $("#setup-obs-tls").checked,
      obsControlEnabled: $("#setup-obs-control").checked,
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
      tunnel_monitoring: draft.tunnelMonitoring,
      tunnel_api_port: draft.tunnelMonitoring
        ? setupNumber("#setup-tunnel-api-port", "Local tunnel API port", { integer: true, min: 1, max: 65535 })
        : (draft.tunnelApiPort ? setupNumber("#setup-tunnel-api-port", "Local tunnel API port", { integer: true, min: 1, max: 65535 }) : null),
    };
    if (draft.streamKey) payload.stream_key = draft.streamKey;
    if (!draft.backupEnabled) payload.backup_stream_key = null;
    else if (draft.backupKey) payload.backup_stream_key = draft.backupKey;
    else if (!c.backup_stream_key_masked) payload.backup_stream_key = randomSetupKey("backup");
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
      obs_control_enabled: draft.obsControlEnabled,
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
    if (stepKey === "source") return { source: draft.source, preferred_protocol: draft.protocol, completed_steps: completed };
    if (stepKey === "ingest") return { ...setupIngestPayload(draft, c), completed_steps: completed };
    if (stepKey === "obs") {
      const payload = { obs_host: draft.obsHost, obs_port: setupNumber("#setup-obs-port", "OBS port", { integer: true, min: 1 }), obs_tls: draft.obsTls, obs_control_enabled: draft.obsControlEnabled, completed_steps: completed };
      if (draft.obsPassword) payload.obs_password = draft.obsPassword;
      return payload;
    }
    return {
      live_scene: draft.liveScene, brb_scene: draft.brbScene, connection_lost_scene: draft.connectionLostScene, reconnecting_scene: draft.reconnectingScene,
      low_bitrate_kbps: setupNumber("#setup-low-bitrate", "Low bitrate threshold", { positive: true }),
      recovery_delay_s: setupNumber("#setup-recovery-delay", "Recovery delay", { min: 0 }), completed_steps: completed,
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
      app.revealedEndpoints = null;
      $("#setup-stream-key").value = "";
      $("#setup-backup-key").value = "";
      $("#setup-obs-password").value = "";
      renderSetupAll();
      if (successMessage) setupShowStatus(successMessage);
      loadSnapshot({ quiet: true });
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
      { key: "srt", label: "SRT URL", value: "srt://" + setupHostPort(host, srtPort) + "?streamid=publish:" + keyShown + "&latency=" + latency, secret: true },
      { key: "obs-server", label: "OBS server", value: "rtmp://" + setupHostPort(host, rtmpPort) + "/", secret: false },
      { key: "obs-key", label: "OBS stream key", value: keyShown, secret: true },
    ];
    if (draft.backupEnabled) {
      rows.push({ key: "backup-rtmp", label: "Backup RTMP URL", value: "rtmp://" + setupHostPort(host, rtmpPort) + "/" + backupShown, secret: true });
      rows.push({ key: "backup-srt", label: "Backup SRT URL", value: "srt://" + setupHostPort(host, srtPort) + "?streamid=publish:" + backupShown + "&latency=" + latency, secret: true });
      rows.push({ key: "backup-obs-key", label: "Backup stream key", value: backupShown, secret: true });
    }
    $("#setup-endpoints").innerHTML = rows.map((row) => `
      <div class="setup-endpoint"><span class="setup-endpoint-label">${esc(row.label)}</span>
      <code data-endpoint-value="${row.key}" data-masked="${esc(row.value)}">${esc(row.value)}</code>
      <span class="setup-endpoint-actions"><button class="btn-mini" type="button" data-endpoint-copy="${row.key}">Copy</button>${row.secret ? `<button class="btn-mini" type="button" data-endpoint-show="${row.key}" aria-pressed="false">Show</button>` : ""}</span></div>`).join("");
    const notes = setupState.payload.deployment_instructions || [];
    $("#setup-deployment-notes").innerHTML = notes.length ? notes.map((note) => `<li>${esc(note)}</li>`).join("") : "<li>Run verification for deployment-specific notes.</li>";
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

  function goToSetupStep(index, focusTab = false) {
    setupState.step = Math.max(0, Math.min(SETUP_STEP_KEYS.length - 1, index));
    setupShowError("");
    renderSetupTabs();
    renderSetupPanel();
    const focusTarget = focusTab ? `#setup-tab-${setupState.step}` : `#setup-panel-${setupState.step} h3`;
    $(focusTarget)?.focus();
  }

  function handleSetupTabKeydown(event) {
    const tab = event.target.closest("[data-setup-step]");
    if (!tab || event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const index = Number(tab.dataset.setupStep);
    const count = SETUP_STEP_KEYS.length;
    const destinations = {
      ArrowLeft: (index + count - 1) % count,
      ArrowRight: (index + 1) % count,
      Home: 0,
      End: count - 1,
    };
    if (!Object.prototype.hasOwnProperty.call(destinations, event.key)) return;
    event.preventDefault();
    goToSetupStep(destinations[event.key], true);
  }

  async function loadSetup() {
    try {
      const data = await setupRequest("/api/setup");
      setupState.payload = data;
      setupState.loaded = true;
      setupState.scenes = [];
      setupState.revealed = null;
      fillSetupForms();
      const steps = data.progress.steps || [];
      const nextIncomplete = steps.findIndex((step) => !step.complete);
      setupState.step = nextIncomplete >= 0 ? nextIncomplete : 5;
      renderSetupAll();
      renderSetupDatalist();
    } catch (err) {
      if (err.status === 401) return;
      $("#setup-progress-text").textContent = "Unavailable";
      setupShowError("Could not load setup: " + err.message);
    }
  }

  async function setupNext() {
    let payload;
    try { payload = buildStepSetupPayload(setupState.step); } catch (err) { setupShowError(err.message); return; }
    const saved = await saveSetupPayload(payload, "Progress saved.");
    if (!saved) return;
    if (setupState.step < 5) goToSetupStep(setupState.step + 1);
  }

  async function revealSetupEndpoints() {
    if (!setupState.revealed || !setupState.revealed.endpoints) {
      let payload;
      try { payload = buildStepSetupPayload(2); } catch (err) { setupShowError(err.message); return null; }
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
    if (code === "auth_required" || code === "auth_failed") return ["Open OBS -> Tools -> WebSocket Server Settings and check the password.", "Enter the same password in StreamKit and test again."];
    if (code === "connection_refused") return ["Start OBS and enable Tools -> WebSocket Server Settings -> Enable WebSocket server.", "Check the OBS host and port (default 4455)."];
    if (code === "timeout") return ["Check that OBS is running and not blocked by a firewall or VPN.", "Confirm OBS listens on the selected WebSocket port."];
    if (code === "host_not_found") return ["Check the OBS host name or IP address. Use 127.0.0.1 when OBS runs on this computer."];
    if (code === "tls_error") return ["Use ws:// unless OBS uses a trusted TLS certificate."];
    return ["Open OBS -> Tools -> WebSocket Server Settings and enable the WebSocket server, then test again."];
  }

  function renderObsResult(result) {
    const el = $("#setup-obs-result");
    el.hidden = false;
    if (result && result.ok) {
      setupState.scenes = Array.isArray(result.scenes) ? result.scenes.slice() : setupState.scenes;
      renderSetupDatalist();
      const chips = setupState.scenes.length ? `<div class="setup-scenes">${setupState.scenes.map((scene) => `<span class="setup-scene-chip">${esc(scene)}</span>`).join("")}</div>` : '<p class="setup-hint">OBS reported no scenes.</p>';
      const controlsEnabled = Boolean(setupState.payload && setupState.payload.config && setupState.payload.config.obs_control_enabled);
      const sceneControls = setupState.scenes.length
        ? `<div class="setup-subhead"><strong>Manual scene switching</strong></div>${controlsEnabled
          ? `<div class="setup-scenes">${setupState.scenes.map((scene) => `<button class="btn btn-sm btn-secondary" type="button" data-obs-switch-scene="${esc(scene)}"${scene === result.current_scene ? " disabled" : ""}>${esc(scene)}</button>`).join("")}</div><p class="setup-hint">Opt-in is enabled. Each click sends SetCurrentProgramScene through the local server.</p>`
          : '<p class="setup-hint">Scene switching is read-only. Enable the manual OBS scene switching opt-in above and save to switch scenes.</p>'}`
        : "";
      el.innerHTML = `<h4>OBS connection OK</h4><div class="setup-check-detail">obs-websocket ${esc(result.obs_websocket_version || "version unknown")}${result.current_scene ? " · current program scene: " + esc(result.current_scene) : ""}</div><div class="setup-subhead"><strong>Scenes discovered</strong> <span class="setup-hint">Scene names are available as suggestions in step 5.</span></div>${chips}${sceneControls}`;
      return;
    }
    const code = result && result.error_code ? result.error_code : "";
    const hints = obsTroubleshootingHints(code);
    el.innerHTML = `<h4>OBS connection failed</h4><div class="setup-check-detail">${esc((result && result.error) || "Could not connect to OBS.")}</div><ul class="setup-troubleshoot">${hints.map((hint) => `<li>${esc(hint)}</li>`).join("")}</ul>`;
  }

  async function switchSetupObsScene(scene) {
    setupShowError("");
    try {
      const result = await setupRequest("/api/setup/obs/scene", { method: "POST", body: { scene } });
      if (!result || !result.ok) {
        renderObsResult({ ok: false, error: (result && result.error) || "OBS rejected the scene switch.", error_code: (result && result.error_code) || "" });
        return;
      }
      renderObsResult({ ok: true, scenes: setupState.scenes, current_scene: result.current_scene || scene, obs_websocket_version: result.obs_websocket_version || "" });
      setupShowStatus(`OBS switched to ${result.current_scene || scene}.`);
    } catch (err) {
      setupShowError(err.message);
    }
  }

  async function testObsConnection() {
    const button = $("#setup-obs-test");
    let payload;
    try {
      const host = $("#setup-obs-host").value.trim();
      if (!host) throw new Error("Enter the OBS WebSocket host (use 127.0.0.1 when OBS runs on this computer).");
      payload = { host, port: setupNumber("#setup-obs-port", "OBS port", { integer: true, min: 1 }), tls: $("#setup-obs-tls").checked };
      const password = $("#setup-obs-password").value;
      if (password) payload.password = password;
    } catch (err) { renderObsResult({ ok: false, error: err.message, error_code: "" }); return; }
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
    const statusText = report.status === "ok" ? "All checks passed. Setup verified." : report.status === "partial" ? "Some checks could not be completed. Review the details below." : "Some checks failed. Use the troubleshooting steps below.";
    const checkItems = (report.checks || []).map((check) => {
      const state = String(check.status || "skipped");
      return `<li class="check-${esc(state)}"><div class="setup-check-title">${esc(check.label || check.key)} <span class="setup-check-state">${esc(state)}</span></div><div class="setup-check-detail">${esc(check.detail || "")}</div></li>`;
    }).join("");
    const troubleshooting = (report.troubleshooting || []).map((item) => `<div class="setup-subhead"><strong>Fix: ${esc(item.check)}</strong></div><div class="setup-check-detail">${esc(item.problem || "")}</div><ul class="setup-troubleshoot">${(item.suggestions || []).map((suggestion) => `<li>${esc(suggestion)}</li>`).join("")}</ul>`).join("");
    el.innerHTML = `<h4>${esc(statusText)}</h4><ul class="setup-checks">${checkItems}</ul>${troubleshooting}`;
    const testList = $("#setup-test-stream");
    const testSteps = report.test_stream || [];
    testList.innerHTML = testSteps.length ? testSteps.map((step) => `<li>${esc(step)}</li>`).join("") : "<li>No test stream steps available.</li>";
  }

  async function runSetupVerify() {
    const button = $("#setup-verify-btn");
    let payload;
    try { payload = buildAllSetupPayload(); } catch (err) { setupShowError(err.message); return; }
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
      loadSnapshot({ quiet: true });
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
    } catch (err) { setupShowError(err.message); }
  }

  async function downloadSetupDiagnostic() {
    try {
      const data = await setupRequest("/api/setup/diagnostic");
      downloadSetupText("streamkit-diagnostic.json", JSON.stringify(data, null, 2) + "\n");
      setupShowStatus("Downloaded diagnostic report with secrets removed.");
    } catch (err) { setupShowError(err.message); }
  }

  async function downloadSetupExport() {
    try {
      const data = await setupRequest("/api/setup/export");
      downloadSetupText("streamkit-setup-export.json", JSON.stringify(data, null, 2) + "\n");
      setupShowStatus("Downloaded safe setup export (no secrets).");
    } catch (err) { setupShowError(err.message); }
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

  /* ---------- Accessible confirmation dialog ---------- */
  let confirmResolver = null;
  let confirmOpener = null;

  function isConfirmOpen() {
    const dialog = $("#confirm-dialog");
    return Boolean(dialog && !dialog.hidden);
  }

  function confirmFocusable(dialog) {
    return Array.from(dialog.querySelectorAll('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'))
      .filter((el) => !el.disabled && !el.hidden && el.offsetParent !== null);
  }

  function closeConfirmDialog(result) {
    const dialog = $("#confirm-dialog");
    if (!dialog || dialog.hidden) return;
    dialog.hidden = true;
    const opener = confirmOpener;
    const resolve = confirmResolver;
    confirmOpener = null;
    confirmResolver = null;
    if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus();
    if (resolve) resolve(Boolean(result));
  }

  function confirmDialog(options = {}) {
    const dialog = $("#confirm-dialog");
    if (!dialog) return Promise.resolve(false);
    if (confirmResolver) closeConfirmDialog(false);
    confirmOpener = options.opener || (document.activeElement instanceof HTMLElement ? document.activeElement : null);
    const title = $("#confirm-title");
    const desc = $("#confirm-desc");
    const okBtn = $("#confirm-ok");
    const cancelBtn = $("#confirm-cancel");
    if (title) title.textContent = options.title || "Confirm action";
    if (desc) desc.textContent = options.message || "Continue with this action?";
    if (okBtn) {
      okBtn.textContent = options.confirmLabel || "Confirm";
      okBtn.className = `btn ${options.danger === false ? "btn-primary" : "btn-danger"}`;
    }
    if (cancelBtn) cancelBtn.textContent = options.cancelLabel || "Cancel";
    dialog.hidden = false;
    const initial = options.danger === false && okBtn ? okBtn : (cancelBtn || okBtn);
    if (initial) initial.focus();
    return new Promise((resolve) => { confirmResolver = resolve; });
  }

  function handleConfirmKeydown(event) {
    const dialog = $("#confirm-dialog");
    if (!dialog || dialog.hidden) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closeConfirmDialog(false);
      return;
    }
    if (event.key !== "Tab") return;
    const focusable = confirmFocusable(dialog);
    if (!focusable.length) { event.preventDefault(); return; }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
      event.preventDefault();
      first.focus();
    }
  }

  function openShortcutsDialog() {
    const dialog = $("#shortcuts-dialog");
    const button = $("#shortcuts-btn");
    if (!dialog) return;
    closeSidebar();
    closeMobileSheet();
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
    if (isConfirmOpen() || $("#auth-overlay").open || event.ctrlKey || event.altKey || event.metaKey) return;
    if (isEditableTarget(event.target)) return;
    const key = event.key;
    if (key === "Escape") {
      if (isShortcutsOpen() || $("#sidebar").classList.contains("open") || !$("#mobile-sheet").hidden) {
        event.preventDefault();
        closeShortcutsDialog();
        closeSidebar();
        closeMobileSheet();
      }
      return;
    }
    if (key === "?") {
      event.preventDefault();
      toggleShortcutsDialog();
      return;
    }
    if (key === "/") { event.preventDefault(); openShortcutsDialog(); return; }
    if (isShortcutsOpen() || app.page === "setup") return;
    const lower = key.toLowerCase();
    if (lower === "b") { event.preventDefault(); runQuickCommand("brb"); }
    else if (lower === "l") { event.preventDefault(); runQuickCommand("live"); }
    else if (lower === "a") { event.preventDefault(); runQuickCommand("auto"); }
    else if (lower === "g") { event.preventDefault(); showPage("overview"); }
    else if (lower === "r") { event.preventDefault(); refreshNow($("#refresh-btn")); }
  }

  /* ---------- Deployment component actions ---------- */
  async function addServer(event) {
    event.preventDefault();
    const name = $("#deploy-name").value.trim();
    const type = $("#deploy-type").value;
    const role = $("#deploy-role").value;
    const host = $("#deploy-host").value.trim();
    const portRaw = $("#deploy-port").value.trim();
    const port = Number(portRaw);
    if (!name) { toast("Component name is required.", "warning"); return; }
    if (!host) { toast("Host is required.", "warning"); return; }
    if (!Number.isInteger(port) || port < 1 || port > 65535) { toast("Port must be a whole number between 1 and 65535.", "warning"); return; }
    const button = event.submitter || $("#deploy-add-form button[type=submit]");
    if (button) { button.disabled = true; button.classList.add("is-pending"); }
    try {
      await apiAction("/api/servers", { method: "POST", action: "servers:write", body: { name, type, role, host, port } });
      await loadSnapshot({ quiet: true });
      toast(`Component registered: ${name}.`, "success", 2800);
      renderAll();
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Could not register component.", "danger", 4200);
      if (button && button.isConnected) { button.disabled = false; button.classList.remove("is-pending"); }
    }
    return false;
  }

  async function deleteServer(id, name, button) {
    if (!(await confirmDialog({
      title: "Remove component",
      message: `Remove registered component "${name}"? This does not stop the component itself.`,
      confirmLabel: "Remove component",
      cancelLabel: "Cancel",
      opener: button,
    }))) return;
    if (button) { button.disabled = true; button.classList.add("is-pending"); }
    try {
      await apiAction(`/api/servers/${encodeURIComponent(id)}`, { method: "DELETE", action: "servers:write" });
      await loadSnapshot({ quiet: true });
      toast(`Component removed: ${name}.`, "success", 2400);
      renderAll();
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Could not remove component.", "danger", 4200);
      if (button && button.isConnected) { button.disabled = false; button.classList.remove("is-pending"); }
    }
  }

  async function shutdownServer(button) {
    if (!(await confirmDialog({
      title: "Shutdown local server",
      message: "Stop the local StreamKit dashboard server? All connected clients will lose sync until it is started again.",
      confirmLabel: "Shutdown server",
      cancelLabel: "Cancel",
      opener: button,
    }))) return;
    if (button) { button.disabled = true; button.classList.add("is-pending"); }
    try {
      await apiAction("/api/shutdown", { method: "POST", action: "shutdown" });
      sync.generation += 1;
      window.clearTimeout(sync.reconnectTimer);
      if (sync.streamAbort) { try { sync.streamAbort.abort(); } catch (err) { /* ignore */ } }
      setSyncState("offline");
      document.body.innerHTML = '<div style="margin:auto;padding:48px 24px;text-align:center;color:#e8eef5;font-family:system-ui,sans-serif;min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;background:#0b0e12"><h1 style="font-size:20px;margin:0">StreamKit server stopped</h1><p style="color:#91a0b3;margin:0;font-size:13px">Dashboard sync is offline. You can close this tab.</p></div>';
    } catch (err) {
      if (err.status !== 401) toast(err.message || "Shutdown failed.", "danger", 4200);
      if (button && button.isConnected) { button.disabled = false; button.classList.remove("is-pending"); }
    }
  }

  async function submitAuth(event) {
    event.preventDefault();
    const input = $("#auth-token-input");
    const errEl = $("#auth-error");
    const token = input ? input.value.trim() : "";
    if (!token) {
      if (errEl) { errEl.hidden = false; errEl.textContent = "Enter the dashboard token."; }
      return;
    }
    authToken = token;
    try { window.sessionStorage.setItem(SESSION_TOKEN_KEY, token); } catch (err) { /* session only */ }
    closeAuth();
    app.authRequired = false;
    sync.attempt = 0;
    setSyncState("connecting");
    const ok = await loadSnapshot({ quiet: true });
    if (sync.state === "auth") return;
    if (ok) {
      await connectStream();
      toast("Connected with dashboard token.", "success", 2200);
    } else {
      setSyncState("reconnecting");
      scheduleReconnect();
      toast("Token saved, but the server is unreachable. Retrying in the background.", "warning", 3600);
    }
  }

  /* ---------- Event wiring ---------- */
  async function handleDocumentClick(event) {
    const target = event.target;
    if (!target || !target.closest) return;

    const pageBtn = target.closest("[data-page]");
    if (pageBtn) { showPage(pageBtn.dataset.page); return; }

    const cmdBtn = target.closest("[data-cmd]");
    if (cmdBtn) { runQuickCommand(cmdBtn.dataset.cmd); return; }

    const autoBtn = target.closest("[data-automation-toggle]");
    if (autoBtn) { toggleAutomation(); return; }

    const refreshBtn = target.closest("[data-refresh-state]");
    if (refreshBtn) {
      if (refreshBtn.getAttribute("aria-disabled") !== "true") refreshNow(refreshBtn);
      return;
    }

    const obsBtn = target.closest("[data-obs-test]");
    if (obsBtn) { runObsTest(obsBtn); return; }

    const obsSceneBtn = target.closest("[data-obs-switch-scene]");
    if (obsSceneBtn) { await switchSetupObsScene(obsSceneBtn.dataset.obsSwitchScene); return; }

    const filterBtn = target.closest("[data-alert-filter]");
    if (filterBtn) { app.alertFilter = filterBtn.dataset.alertFilter === "unread" ? "unread" : "all"; renderActivePage(); syncCommandButtons(); return; }

    const ackBtn = target.closest("[data-alert-ack]");
    if (ackBtn) { acknowledgeAlerts(ackBtn.dataset.alertAck, ackBtn); return; }

    if (target.closest("#alerts-ack-all")) { acknowledgeAlerts(null, target.closest("#alerts-ack-all")); return; }

    const toggleSource = target.closest("[data-toggle-source]");
    if (toggleSource) { await toggleSourceReveal(toggleSource.dataset.toggleSource); return; }

    const copySource = target.closest("[data-copy-source]");
    if (copySource) { await copySourceField(copySource.dataset.copySource, copySource.dataset.copyField, copySource); return; }

    const deleteBtn = target.closest("[data-delete-server]");
    if (deleteBtn) { await deleteServer(deleteBtn.dataset.deleteServer, deleteBtn.dataset.serverName || "component", deleteBtn); return; }

    if (target.closest("#diag-download-report")) { downloadSetupDiagnostic(); return; }
    if (target.closest("#diag-download-export")) { downloadSetupExport(); return; }
    if (target.closest("#diag-download-relay")) { downloadSetupRelay(); return; }

    if (target.closest("#settings-token-btn")) { openAuth(app.authRequired, ""); return; }
    if (target.closest("#settings-forget-token")) { forgetSavedToken(); return; }
    if (target.closest("#settings-shortcuts-btn")) { openShortcutsDialog(); return; }
    const shutdownBtn = target.closest("#settings-shutdown-btn");
    if (shutdownBtn) { await shutdownServer(shutdownBtn); return; }

    const setupStep = target.closest("[data-setup-step]");
    if (setupStep) { goToSetupStep(Number(setupStep.dataset.setupStep), true); return; }

    const endpointCopy = target.closest("[data-endpoint-copy]");
    if (endpointCopy) {
      const epKey = endpointCopy.dataset.endpointCopy;
      const endpoints = await revealSetupEndpoints();
      if (!endpoints) return;
      const liveButton = document.querySelector(`[data-endpoint-copy="${epKey}"]`) || endpointCopy;
      const ok = await copyText(revealedEndpointValue(endpoints, epKey));
      flashButton(liveButton, ok ? "Copied!" : "Copy failed");
      return;
    }
    const endpointShow = target.closest("[data-endpoint-show]");
    if (endpointShow) {
      const epKey = endpointShow.dataset.endpointShow;
      const codeEl = document.querySelector(`[data-endpoint-value="${epKey}"]`);
      if (endpointShow.getAttribute("aria-pressed") === "true") {
        if (codeEl) codeEl.textContent = codeEl.dataset.masked || "****";
        endpointShow.textContent = "Show";
        endpointShow.setAttribute("aria-pressed", "false");
        return;
      }
      const endpoints = await revealSetupEndpoints();
      if (!endpoints) return;
      const liveCode = document.querySelector(`[data-endpoint-value="${epKey}"]`);
      const liveShow = document.querySelector(`[data-endpoint-show="${epKey}"]`);
      if (!liveCode || !liveShow) return;
      liveCode.textContent = revealedEndpointValue(endpoints, epKey);
      liveShow.textContent = "Hide";
      liveShow.setAttribute("aria-pressed", "true");
      return;
    }
  }

  function handleDocumentChange(event) {
    const target = event.target;
    if (!target || !target.matches) return;
    if (target.matches("[data-setting-target]")) { updateTarget(target); return; }
    if (target.matches('input[name="setup-source"]') && setupState.payload) {
      const source = (setupState.payload.options.sources || []).find((item) => item.key === target.value);
      if (source && source.default_protocol) $("#setup-protocol").value = source.default_protocol;
      return;
    }
    if (target.id === "setup-backup-enabled" && setupState.payload) renderSetupEndpoints();
  }

  function handleDocumentInput(event) {
    const target = event.target;
    if (target && target.closest && target.closest("#page-setup") && setupState.payload) renderSetupEndpoints();
  }

  function debounce(fn, ms) {
    let timer = 0;
    return function debounced() { window.clearTimeout(timer); timer = window.setTimeout(fn, ms); };
  }

  function bindEvents() {
    document.addEventListener('submit', async (event) => {
    if (!event.target || event.target.id !== 'ingest-settings-form') return;
    event.preventDefault();
    const form = event.target;
    const error = form.querySelector('#ingest-settings-error');
    const ingests = [1, 2, 3].map((number) => ({ name: form.elements['name-' + number].value.trim(), url: form.elements['url-' + number].value.trim(), clear_url: Boolean(form.elements['clear-' + number] && form.elements['clear-' + number].checked) }));
    for (let index = 0; index < ingests.length; index += 1) {
      const item = ingests[index];
      let message = '';
      if (!item.name) message = 'Ingest ' + (index + 1) + ' name is required.';
      else if (item.url && !/^(rtmp|rtmps|srt|srtla):\/\/[^\s]+$/i.test(item.url)) message = 'Ingest ' + (index + 1) + ' URL must start with rtmp://, rtmps://, srt:// or srtla:// and contain no spaces.';
      if (message) { error.textContent = message; error.hidden = false; form.elements[(item.name ? 'url-' : 'name-') + (index + 1)].focus(); return; }
    }
    error.hidden = true;
    const result = await sendStateCommand('settings.update', { ingests });
    if (!result) { const currentError = document.querySelector('#ingest-settings-error'); if (currentError) { currentError.textContent = 'Could not save ingest settings. Check each name and URL, then try again.'; currentError.hidden = false; } }
  });
  document.addEventListener('click', (event) => {
    const mute = event.target.closest ? event.target.closest('[data-ingest-mute]') : null;
    const fix = event.target.closest ? event.target.closest('[data-ingest-fix]') : null;
    if (mute && !mute.disabled) { const id = mute.getAttribute('data-ingest-mute'); if (simulatedMutedIngests.has(id)) simulatedMutedIngests.delete(id); else simulatedMutedIngests.add(id); renderIngestsContent(); toast('Mute state changed in local simulation only.'); }
    if (fix && !fix.disabled) { simulatedMutedIngests.delete(fix.getAttribute('data-ingest-fix')); renderIngestsContent(); toast('Fix simulation complete. No ingest server or OBS state was changed.'); }
  });
  document.addEventListener("click", handleDocumentClick);
    document.addEventListener("change", handleDocumentChange);
    document.addEventListener("input", handleDocumentInput);
    document.addEventListener("keydown", handleShortcutKeydown);

    $("#hamburger").addEventListener("click", () => {
      if ($("#sidebar").classList.contains("open")) closeSidebar(); else openSidebar();
    });
    $("#sidebar-close").addEventListener("click", closeSidebar);
    $("#sidebar-scrim").addEventListener("click", closeSidebar);

    $("#refresh-btn").addEventListener("click", () => refreshNow($("#refresh-btn")));
    $("#sync-retry-btn").addEventListener("click", () => {
      if (sync.state === "auth") openAuth(true, "");
      else retryNow();
    });
    $("#auth-btn").addEventListener("click", () => openAuth(app.authRequired, ""));
    $("#shortcuts-btn").addEventListener("click", toggleShortcutsDialog);
    $("#shortcuts-close").addEventListener("click", closeShortcutsDialog);
    $("#shortcuts-dialog").addEventListener("click", (event) => { if (event.target === event.currentTarget) closeShortcutsDialog(); });
    $("#confirm-dialog").addEventListener("keydown", handleConfirmKeydown);
    $("#confirm-dialog").addEventListener("click", (event) => { if (event.target === event.currentTarget) closeConfirmDialog(false); });
    $("#confirm-close").addEventListener("click", () => closeConfirmDialog(false));
    $("#confirm-cancel").addEventListener("click", () => closeConfirmDialog(false));
    $("#confirm-ok").addEventListener("click", () => closeConfirmDialog(true));

    $("#auth-form").addEventListener("submit", submitAuth);
    $("#auth-close-btn").addEventListener("click", closeAuth);
    $("#auth-clear-btn").addEventListener("click", forgetSavedToken);
    $("#auth-overlay").addEventListener("close", () => { $("#auth-token-input").value = ""; });
    $("#auth-overlay").addEventListener("click", (event) => {
      if (event.target === event.currentTarget) closeAuth();
    });

    $("#dock-sheet-toggle").addEventListener("click", () => {
      if ($("#mobile-sheet").hidden) openMobileSheet(); else closeMobileSheet();
    });
    $("#mobile-sheet-close").addEventListener("click", closeMobileSheet);
    $("#dock-alerts-btn").addEventListener("click", () => { closeMobileSheet(); showPage("alerts"); });
    $("#dock-pages-btn").addEventListener("click", () => { closeMobileSheet(); openSidebar(); });
    $("#dock-reconnect-btn").addEventListener("click", () => { closeMobileSheet(); retryNow(); });

    $("#deploy-content").addEventListener("submit", (event) => {
      if (event.target && event.target.id === "deploy-add-form") addServer(event);
    });

    $("#connection-overlay-mode").addEventListener("change", updateConnectionOverlay);
    $("#connection-overlay-preview-state").addEventListener("change", updateConnectionOverlay);
    $("#connection-overlay-copy").addEventListener("click", copyConnectionOverlay);
    const overlayTokenInput = $("#connection-overlay-token");
    if (overlayTokenInput) {
      try {
        overlayTokenInput.value = window.sessionStorage.getItem(OVERLAY_TOKEN_KEY) || "";
      } catch (err) { /* session only */ }
      overlayTokenInput.addEventListener("input", () => {
        const value = overlayTokenInput.value.trim();
        try {
          if (value) window.sessionStorage.setItem(OVERLAY_TOKEN_KEY, value);
          else window.sessionStorage.removeItem(OVERLAY_TOKEN_KEY);
        } catch (err) { /* session only */ }
        updateConnectionOverlay();
      });
    }
    updateConnectionOverlay();
    $("#overlay-form").addEventListener("input", queueOverlayPreview);
    $("#overlay-form").addEventListener("submit", downloadOverlay);
    document.addEventListener("visibilitychange", () => { if (document.hidden) hidePhoneQr(); });
    window.addEventListener("pagehide", hidePhoneQr);
    $("#backup-plan").addEventListener("input", updateBackupPlan);
    const relayHost = $("#plan-host");
    const copyHost = $("#plan-copy");
    relayHost.addEventListener("change", () => { copyHost.disabled = !relayHost.value; });
    copyHost.addEventListener("click", async () => {
      if (!relayHost.value) return;
      flashButton(copyHost, await copyText(relayHost.value) ? "Copied!" : "Copy failed");
    });
    $("#connect-scenario").addEventListener("change", () => loadConnect());
    $("#connect-refresh").addEventListener("click", () => loadConnect());
    $("#connect-probe").addEventListener("click", () => loadConnect(true));
    $("#connect-result").addEventListener("click", copyConnectUrl);
    $("#setup-back").addEventListener("click", () => { if (setupState.step > 0) goToSetupStep(setupState.step - 1); });
    $("#setup-next").addEventListener("click", setupNext);
    $("#setup-tabs").addEventListener("keydown", handleSetupTabKeydown);
    $("#setup-obs-test").addEventListener("click", testObsConnection);
    $("#setup-verify-btn").addEventListener("click", runSetupVerify);
    $("#setup-save-btn").addEventListener("click", async () => {
      try {
        if (!setupState.payload) await loadSetup();
        if (setupState.payload) await saveSetupPayload(buildAllSetupPayload(), "Settings saved.");
      } catch (err) { setupShowError(err.message); }
    });
    $("#setup-download-relay").addEventListener("click", downloadSetupRelay);
    $("#setup-download-diagnostic").addEventListener("click", downloadSetupDiagnostic);
    $("#setup-download-export").addEventListener("click", downloadSetupExport);

    window.addEventListener("resize", debounce(drawAllCharts, 100));
  }

  /* ---------- Boot ---------- */
  function boot() {
    bindEvents();
    const initialHash = (window.location.hash || "").replace(/^#/, "");
    showPage(PAGES[initialHash] ? initialHash : "overview", { updateHash: false });
    updateChrome();
    startWatchdogs();
    loadSnapshot({ quiet: true }).then((ok) => {
      if (sync.state === "auth") return;
      if (ok) connectStream();
      else { setSyncState("reconnecting"); scheduleReconnect(); }
    });
  }

  boot();

})();
