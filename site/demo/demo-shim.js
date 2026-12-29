/* Static interactive demo shim for the real StreamKit dashboard UI.
 * Intercepts only /api/ requests and serves synthetic state. No server calls,
 * credentials or real stream data are used. */
(() => {
  "use strict";

  const data = window.STREAMKIT_DEMO_DATA;
  if (!data || !data.state) return;

  // The real app uses root-absolute URLs for its static overlay preview assets.
  // GitHub Pages serves the demo under /streamkit/demo/, so resolve these
  // known static assets against the demo directory instead of the domain root.
  const NativeURL = window.URL;
  const demoBase = new NativeURL("./", window.location.href);
  function DemoURL(input, base) {
    if (typeof input === "string" && /^\/(?:connection-overlay\.html|alert-state-[^/]+\.svg)(?:[?#]|$)/.test(input)) {
      return new NativeURL(input.slice(1), demoBase);
    }
    return base === undefined ? new NativeURL(input) : new NativeURL(input, base);
  }
  DemoURL.prototype = NativeURL.prototype;
  Object.setPrototypeOf(DemoURL, NativeURL);
  window.URL = DemoURL;

  const originalFetch = window.fetch.bind(window);
  const nowSec = () => Date.now() / 1000;
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const escapeHtml = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

  const TIME_KEYS = new Set(["generated_at", "at", "started_at", "last_updated", "updated_at", "checked_at", "verified_at", "timestamp"]);
  function shiftTimes(node, offset) {
    if (Array.isArray(node)) {
      node.forEach((item) => shiftTimes(item, offset));
    } else if (node && typeof node === "object") {
      Object.keys(node).forEach((key) => {
        if (TIME_KEYS.has(key) && typeof node[key] === "number") node[key] += offset;
        else shiftTimes(node[key], offset);
      });
    }
    return node;
  }

  const loadedAt = nowSec();
  const offset = loadedAt - Number(data.base_time || data.state.generated_at || loadedAt);
  const state = shiftTimes(clone(data.state), offset);
  const setup = shiftTimes(clone(data.setup), offset);
  const baseUptime = Number(state.health && state.health.uptime_seconds) || 0;
  let revision = Number(state.revision) || 0;
  let setupPayload = setup;
  const subscribers = new Set();

  state.health = Object.assign({}, state.health, { uptime_seconds: baseUptime });
  state.setup = clone(setupPayload);

  function maskKey(value) {
    const text = String(value || "");
    if (!text) return "";
    return text.length <= 4 ? "*".repeat(text.length) : "*".repeat(text.length - 4) + text.slice(-4);
  }

  function hostPort(host, port) {
    const clean = String(host || "").trim();
    if (clean.includes(":") && !clean.startsWith("[")) return `[${clean}]:${port}`;
    return `${clean}:${port}`;
  }

  function endpointsFromConfig(config) {
    const rtmpHost = hostPort(config.advertise_host, config.rtmp_port);
    const srtHost = hostPort(config.advertise_host, config.srt_port);
    const one = (shown) => ({
      name: shown,
      rtmp_url: `rtmp://${rtmpHost}/${shown}`,
      obs_rtmp_server: `rtmp://${rtmpHost}/`,
      obs_stream_key: shown,
      srt_url: `srt://${srtHost}?streamid=publish:${shown}&latency=${config.srt_min_latency_ms}`,
      srt_host: config.advertise_host,
      srt_port: config.srt_port,
      srt_latency_ms: config.srt_min_latency_ms,
      rtmp_port: config.rtmp_port,
    });
    const primaryKey = config.stream_key_masked || "****";
    return {
      primary: one(primaryKey),
      backup: config.backup_stream_key_masked ? one(config.backup_stream_key_masked) : null,
    };
  }

  function syncSetup() {
    const config = setupPayload.config;
    setupPayload.endpoints = endpointsFromConfig(config);
    const completed = new Set(config.completed_steps || []);
    if (setupPayload.progress && Array.isArray(setupPayload.progress.steps)) {
      setupPayload.progress.steps = setupPayload.progress.steps.map((step) => Object.assign({}, step, { complete: completed.has(step.key) }));
      const count = setupPayload.progress.steps.filter((step) => step.complete).length;
      setupPayload.progress.completed = count;
      setupPayload.progress.total = setupPayload.progress.steps.length;
      setupPayload.progress.percent = Math.round((count * 100) / Math.max(1, setupPayload.progress.steps.length));
    }
    state.setup = {
      configured: Boolean(setupPayload.configured),
      config: clone(config),
      progress: clone(setupPayload.progress),
      endpoints: clone(setupPayload.endpoints),
      obs_ws_url: setupPayload.obs_ws_url,
      deployment_instructions: clone(setupPayload.deployment_instructions),
      options: clone(setupPayload.options),
    };
    const endpoints = setupPayload.endpoints;
    state.sources = [
      Object.assign({ id: "primary", label: "Primary ingest", source_type: config.source, protocol: config.preferred_protocol, ready: state.monitoring && state.monitoring.primary_ready }, endpoints.primary),
    ];
    if (endpoints.backup) {
      state.sources.push(Object.assign({ id: "backup", label: "Backup ingest", source_type: config.source, protocol: config.preferred_protocol, ready: state.monitoring && state.monitoring.backup_ready }, endpoints.backup));
    }
    if (state.stream) {
      state.stream.active_source = endpoints.primary.obs_stream_key;
      state.automation.thresholds = { low_bitrate_kbps: config.low_bitrate_kbps, recovery_delay_s: config.recovery_delay_s };
      state.automation.scene_map = Object.assign({}, state.automation.scene_map, {
        starting: config.reconnecting_scene,
        live: config.live_scene,
        reconnecting: config.connection_lost_scene,
        brb: config.brb_scene,
      });
    }
  }
  syncSetup();

  function snapshot() {
    const t = nowSec();
    state.generated_at = t;
    state.health.uptime_seconds = baseUptime + Math.max(0, t - loadedAt);
    if (state.stream && state.stream.measured) {
      state.stream.last_updated = t;
      state.stream.stale = false;
    }
    if (state.monitoring) state.monitoring.updated_at = t;
    if (state.obs && state.obs.checked_at) {
      state.obs.checked_at = t - 20;
      state.obs.stale = false;
    }
    return clone(state);
  }

  function jsonResponse(payload, status = 200) {
    return new Response(JSON.stringify(payload), {
      status,
      headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  function sessionHistory(params) {
    const rawLimit = params.getAll("limit").filter(Boolean).pop() || "50";
    if (!/^[+-]?\d+$/.test(rawLimit.trim())) {
      return jsonResponse({ error: "limit must be an integer" }, 400);
    }
    const limit = Number(rawLimit);
    if (limit < 1 || limit > 200) {
      return jsonResponse({ error: "limit must be between 1 and 200" }, 400);
    }

    // Like the local endpoint, summarize only the newest records returned.
    const sessions = data.history.slice(0, limit);
    const values = (key) => sessions.map((session) => session[key]).filter(Number.isFinite);
    const sum = (items) => items.length ? items.reduce((total, value) => total + value, 0) : null;
    const average = (items) => items.length ? sum(items) / items.length : null;
    const durations = values("duration_seconds");
    return jsonResponse({
      sessions,
      summary: {
        session_count: sessions.length,
        total_duration_seconds: sum(durations),
        average_duration_seconds: average(durations),
        average_bitrate_kbps: average(values("avg_bitrate_kbps")),
        total_disconnect_count: sum(values("disconnect_count")),
        total_disconnected_seconds: sum(values("disconnected_seconds")),
      },
    });
  }

  function broadcast() {
    const payload = snapshot();
    subscribers.forEach((subscriber) => subscriber.send("state", payload, revision));
  }

  function commit(type, message) {
    revision += 1;
    state.revision = revision;
    const t = nowSec();
    state.generated_at = t;
    state.activity = state.activity || [];
    state.activity.unshift({ revision, at: t, type, message });
    state.activity = state.activity.slice(0, 40);
    syncSetup();
    broadcast();
    return revision;
  }

  function sseResponse(signal) {
    const encoder = new TextEncoder();
    let heartbeat = 0;
    let closed = false;
    let subscriber = null;
    let closeStream = null;
    function cleanup() {
      if (closed) return;
      closed = true;
      window.clearInterval(heartbeat);
      if (subscriber) subscribers.delete(subscriber);
      if (closeStream) {
        try { closeStream(); } catch (err) { /* already closed */ }
        closeStream = null;
      }
    }
    return new Response(new ReadableStream({
      start(controller) {
        closeStream = () => controller.close();
        function send(event, payload, id) {
          if (closed) return;
          try {
            let block = `event: ${event}\n`;
            if (id !== undefined && id !== null) block += `id: ${id}\n`;
            block += `data: ${JSON.stringify(payload)}\n\n`;
            controller.enqueue(encoder.encode(block));
          } catch (err) {
            cleanup();
          }
        }
        subscriber = { send };
        subscribers.add(subscriber);
        send("snapshot", snapshot(), revision);
        heartbeat = window.setInterval(() => send("heartbeat", { revision, at: nowSec() }, null), 10000);
        if (signal) {
          if (signal.aborted) cleanup();
          else signal.addEventListener("abort", cleanup, { once: true });
        }
      },
      cancel() { cleanup(); },
    }), { status: 200, headers: { "Content-Type": "text/event-stream", "Cache-Control": "no-cache" } });
  }

  function readBody(init) {
    if (!init || init.body === undefined || init.body === null) return {};
    if (typeof init.body === "string") {
      try { return JSON.parse(init.body); } catch (err) { return {}; }
    }
    return {};
  }

  function isoNow() { return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00"); }

  function applySetupUpdate(payload) {
    const config = setupPayload.config;
    const allowed = [
      "deployment", "source", "preferred_protocol", "advertise_host", "rtmp_port", "srt_port",
      "srt_min_latency_ms", "obs_host", "obs_port", "obs_tls", "live_scene", "brb_scene",
      "connection_lost_scene", "reconnecting_scene", "low_bitrate_kbps", "recovery_delay_s",
    ];
    allowed.forEach((key) => {
      if (Object.prototype.hasOwnProperty.call(payload, key)) config[key] = payload[key];
    });
    if (typeof payload.stream_key === "string" && payload.stream_key.trim()) {
      config.stream_key_masked = maskKey(payload.stream_key.trim());
      config.stream_key_configured = true;
    }
    if (Object.prototype.hasOwnProperty.call(payload, "backup_stream_key")) {
      if (payload.backup_stream_key === null || payload.backup_stream_key === "") {
        config.backup_stream_key_masked = null;
      } else if (typeof payload.backup_stream_key === "string") {
        config.backup_stream_key_masked = maskKey(payload.backup_stream_key.trim());
      }
    }
    if (typeof payload.obs_password === "string" && payload.obs_password) config.obs_password_configured = true;
    if (Array.isArray(payload.completed_steps)) config.completed_steps = Array.from(new Set(payload.completed_steps.concat(config.completed_steps || [])));
    setupPayload.configured = true;
    syncSetup();
  }

  function renderOverlayHtml(options) {
    const kinds = { brb: "Be right back", offline: "Stream offline", lowbitrate: "Low Bitrate" };
    const kind = Object.prototype.hasOwnProperty.call(kinds, options.kind) ? options.kind : "brb";
    const title = String(options.text || "").trim() || kinds[kind];
    if (kind === "lowbitrate") {
      const background = options.background === "dark" ? "#10131c" : "transparent";
      return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Low Bitrate | StreamKit Overlay</title>
<style>body{margin:0;background:${background}}h1{position:absolute;bottom:7.5%;left:5%;width:90%;margin:0;text-align:center;overflow-wrap:anywhere;color:white;font:bold max(10px,4vmin)/1.15 Arial,Helvetica,sans-serif;-webkit-text-stroke:.095em black;paint-order:stroke fill;text-shadow:0 .055em .08em black}</style>
</head><body><h1>${escapeHtml(title)}</h1></body></html>`;
    }
    const transparent = options.background === "transparent";
    const bodyBackground = transparent
      ? "transparent"
      : "radial-gradient(circle at 50% 20%, #20304f, #0b0e12 68%)";
    const cardStyle = transparent
      ? ".overlay{padding:2.4vw 4vw;border-radius:1.4vw;background:rgba(11,14,18,.9);box-shadow:0 1vw 3vw rgba(0,0,0,.38)}"
      : ".overlay{padding:3vw 5vw;max-width:88vw}";
    return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>StreamKit overlay demo</title>
<style>html,body{margin:0;width:100%;height:100%;overflow:hidden}body{display:grid;place-items:center;background:${bodyBackground};color:#f4f7fb;font-family:system-ui,sans-serif}${cardStyle}.overlay{text-align:center}.kicker{margin:0 0 .7em;font-size:clamp(12px,1.1vw,18px);font-weight:750;letter-spacing:.18em;text-transform:uppercase;opacity:.72}h1{margin:0;font-size:clamp(30px,6vw,96px);line-height:1.04;letter-spacing:-.035em}</style></head>
<body><main class="overlay"><p class="kicker">StreamKit · Synthetic demo overlay</p><h1>${escapeHtml(title)}</h1></main></body></html>`;
  }

  function demoConnect(scenario, probe) {
    const encoder = (advertise_host) => endpointsFromConfig({ ...setupPayload.config, advertise_host }).primary;
    const address = "203.0.113.8";
    const modes = [
      { mode: "local", label: "Local PC", status: "available", reason: "Use this address only on the streaming PC.", encoder: encoder("127.0.0.1") },
      { mode: "lan", label: "Local network / Wi-Fi", status: "available", reason: "Connect your phone and PC to the same network. Guest Wi-Fi may isolate devices.", encoder: encoder("192.168.1.20") },
      { mode: "direct", label: "Direct internet connection", status: "needs_setup", reason: "Check router forwarding and test from a different network.", encoder: probe ? encoder(address) : null },
      { mode: "vpn", label: "Secure VPN connection", status: "needs_setup", reason: "Connect both devices to a reachable VPN endpoint." },
      { mode: "relay", label: "Self-hosted relay", status: "needs_setup", reason: "Use a reachable relay when direct connections are blocked." },
    ];
    const recommended = scenario === "remote" ? (probe ? "direct" : "relay") : scenario === "local" ? "local" : "lan";
    const public_ip = probe ? { status: "ok", address } : { status: "not_checked" };
    return jsonResponse({ synthetic_demo: true, configured: true, phone_hosts: ["192.168.1.20"], modes, recommended, detected: { public_ip } });
  }

  async function route(requestUrl, init) {
    const url = new URL(String(requestUrl), window.location.href);
    const path = url.pathname.replace(/\/+$/, "") || "/";
    const method = String((init && init.method) || "GET").toUpperCase();
    const body = readBody(init);

    if (method === "GET" && path === "/api/connect") return demoConnect(url.searchParams.get("scenario"), false);
    if (method === "POST" && path === "/api/connect/public-ip") return demoConnect(url.searchParams.get("scenario"), true);
    if (method === "GET" && path === "/api/state") return jsonResponse(snapshot());
    if (method === "GET" && path === "/api/events") return sseResponse(init && init.signal);
    if (method === "GET" && path === "/api/health") return jsonResponse(snapshot().health);
    if (method === "GET" && path === "/api/alerts") return jsonResponse(clone(state.alerts));
    if (method === "GET" && path === "/api/history") return sessionHistory(url.searchParams);
    if (method === "GET" && path === "/api/servers") return jsonResponse({ servers: clone(state.servers) });
    if (method === "GET" && path === "/api/setup") return jsonResponse(clone(setupPayload));
    if (method === "GET" && path === "/api/setup/diagnostic") {
      return jsonResponse({
        generated_at: nowSec(),
        application: { name: "StreamKit demo", version: "1.0.0", synthetic: true },
        setup: { configured: true, deployment: setupPayload.config.deployment },
        checks: [{ key: "demo", status: "pass", detail: "Synthetic demo data; no local endpoints were contacted." }],
      });
    }
    if (method === "GET" && path === "/api/setup/export") {
      return jsonResponse({ version: 1, exported_at: new Date().toISOString(), synthetic_demo: true, config: clone(setupPayload.config) });
    }

    if (method === "POST" && path === "/api/state/command") {
      const expected = body.expected_revision;
      if (typeof expected === "number" && expected !== revision) {
        return jsonResponse({
          error: "State changed on another client. The latest state has been sent; review and try again.",
          conflict: true,
          current_revision: revision,
          state: snapshot(),
        }, 409);
      }
      const type = String(body.type || "");
      const args = body.payload && typeof body.payload === "object" ? body.payload : {};
      let message = "";
      if (type === "automation.set") {
        if (Object.prototype.hasOwnProperty.call(args, "enabled")) state.automation.enabled = Boolean(args.enabled);
        if (Object.prototype.hasOwnProperty.call(args, "manual_override")) state.automation.manual_override = args.manual_override;
        if (![null, "live", "brb"].includes(state.automation.manual_override)) {
          return jsonResponse({ error: "automation.manual_override must be null, 'live' or 'brb'" }, 400);
        }
        state.automation.updated_at = nowSec();
        if (state.automation.manual_override === "brb") {
          state.automation.status = "manual_brb";
          state.automation.status_label = "Manual BRB override";
          message = "Automation manual override set to BRB.";
        } else if (state.automation.manual_override === "live") {
          state.automation.status = "manual_live";
          state.automation.status_label = "Manual Live override";
          message = "Automation manual override set to Live.";
        } else if (!state.automation.enabled) {
          state.automation.status = "disabled";
          state.automation.status_label = "Disabled";
          message = "Automation disabled.";
        } else {
          state.automation.status = "automatic";
          state.automation.status_label = "Armed";
          message = "Automation returned to automatic.";
        }
      } else if (type === "settings.update") {
        if (Object.prototype.hasOwnProperty.call(args, "stream_target")) {
          if (!state.settings.available_targets.includes(args.stream_target)) {
            return jsonResponse({ error: "Unsupported stream target." }, 400);
          }
          state.settings.stream_target = args.stream_target;
          state.settings.updated_at = nowSec();
          message = `Stream target set to ${args.stream_target}.`;
        } else if (Object.prototype.hasOwnProperty.call(args, "ingests")) {
          message = "Ingest settings updated (synthetic demo).";
        } else {
          return jsonResponse({ error: "Unsupported settings update." }, 400);
        }
      } else {
        return jsonResponse({ error: `Unsupported command type in the demo: ${type}` }, 400);
      }
      const nextRevision = commit(type, message);
      return jsonResponse({
        ok: true,
        duplicate: false,
        command_id: body.command_id,
        revision: nextRevision,
        result: { synthetic_demo: true },
        state: snapshot(),
      });
    }

    if (method === "POST" && path === "/api/alerts/ack") {
      const items = (state.alerts && state.alerts.items) || [];
      let changed = 0;
      items.forEach((item) => {
        if (item.acknowledged) return;
        if (body.all === true || (body.id && item.id === body.id)) {
          item.acknowledged = true;
          item.acknowledged_at = nowSec();
          changed += 1;
        }
      });
      if (changed) {
        state.alerts.unread_count = items.filter((item) => !item.acknowledged).length;
        commit("alerts.acknowledged", `Acknowledged ${changed} alert(s).`);
      }
      return jsonResponse({ ok: true, acknowledged: changed, unread_count: state.alerts.unread_count || 0 });
    }

    if (method === "POST" && path === "/api/setup/obs/test") {
      const t = nowSec();
      const result = {
        ok: true,
        host: body.host || setupPayload.config.obs_host,
        port: Number(body.port || setupPayload.config.obs_port),
        tls: Boolean(body.tls),
        obs_websocket_version: "5.5.0",
        obs_version: "32.0.0",
        rpc_version: 1,
        authenticated: false,
        scenes: ["Live", "BRB", "Signal Lost", "Reconnecting"],
        current_scene: "Live",
        error: null,
        error_code: null,
        elapsed_ms: 4.0,
        synthetic_demo: true,
      };
      state.obs = {
        connected: true,
        status: "connected",
        status_label: "Connected",
        scenes: result.scenes.slice(),
        current_scene: "Live",
        version: result.obs_websocket_version,
        checked_at: t,
        stale: false,
        error: null,
        error_code: null,
        control_supported: false,
        note: "Synthetic demo probe. Live scene switching is not connected yet.",
      };
      commit("obs.probe", "OBS connection test succeeded (synthetic demo).");
      return jsonResponse(result);
    }

    if (method === "POST" && path === "/api/setup/reveal") {
      const base = endpointsFromConfig(setupPayload.config);
      const reveal = (item, key) => Object.assign({}, item, {
        name: key,
        rtmp_url: item.rtmp_url.replace(/[^/]+$/, key),
        obs_stream_key: key,
        srt_url: item.srt_url.replace(/publish:[^&]+/, `publish:${key}`),
      });
      return jsonResponse({
        endpoints: {
          primary: reveal(base.primary, "demo-primary-key"),
          backup: base.backup ? reveal(base.backup, "demo-backup-key") : null,
        },
        synthetic_demo: true,
      });
    }

    if (method === "POST" && path === "/api/setup") {
      if (body && typeof body === "object") applySetupUpdate(body);
      return jsonResponse(clone(setupPayload));
    }

    if (method === "POST" && path === "/api/setup/verify") {
      setupPayload.config.verified_at = nowSec();
      const completed = new Set(setupPayload.config.completed_steps || []);
      completed.add("verify");
      setupPayload.config.completed_steps = Array.from(completed);
      syncSetup();
      commit("setup.verified", "Setup verification completed (synthetic demo).");
      return jsonResponse({
        setup: clone(setupPayload),
        verification: {
          status: "ok",
          checks: [
            { key: "config", label: "Configuration", status: "pass", detail: "Synthetic demo configuration is valid." },
            { key: "ports", label: "Ports", status: "pass", detail: "RTMP and SRT ports are available in this demo." },
            { key: "obs", label: "OBS", status: "pass", detail: "Simulated OBS v5.5.0 connection with four scenes." },
            { key: "relay", label: "Relay monitoring", status: "pass", detail: "Synthetic 3,420 kbps sample is available." },
          ],
          troubleshooting: [],
          test_stream: [
            "Real verification contacts the configured endpoints. This demo does not make network requests.",
            "Run StreamKit locally to test with MediaMTX, FFmpeg and OBS.",
          ],
        },
      });
    }

    if (method === "POST" && path === "/api/setup/relay") {
      return jsonResponse({
        filename: "mediamtx-demo.yml",
        yaml: "# Synthetic demo MediaMTX config generated by the StreamKit public demo.\n# Run StreamKit locally for a real configuration.\nlogLevel: info\napi: yes\nmetrics: yes\n",
      });
    }

    if (method === "POST" && path === "/api/overlay") {
      return jsonResponse({ html: renderOverlayHtml(body || {}) });
    }

    if (method === "POST" && path === "/api/servers") {
      const name = String(body.name || "").trim();
      const host = String(body.host || "").trim();
      const port = Number(body.port);
      if (!name || !host || !Number.isInteger(port) || port < 1 || port > 65535) {
        return jsonResponse({ error: "Name, host and a valid port are required." }, 400);
      }
      const created = {
        id: `demo-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
        name,
        type: String(body.type || "custom"),
        role: String(body.role || "custom"),
        host,
        port,
        enabled: true,
        notes: "",
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      state.servers.push(created);
      commit("servers.updated", `Server added: ${name}.`);
      return jsonResponse(created, 201);
    }

    if (method === "DELETE" && path.startsWith("/api/servers/")) {
      const id = decodeURIComponent(path.slice("/api/servers/".length));
      const index = state.servers.findIndex((item) => item.id === id);
      if (index < 0) return jsonResponse({ error: "server not found" }, 404);
      const removed = state.servers.splice(index, 1)[0];
      commit("servers.updated", `Server removed: ${removed.name}.`);
      return jsonResponse({ ok: true, id });
    }

    if (method === "POST" && path === "/api/shutdown") {
      return jsonResponse({ error: "Shutdown is disabled in the public demo." }, 403);
    }

    return jsonResponse({ error: "This API route is not available in the public demo." }, 404);
  }

  window.fetch = (input, init = {}) => {
    const raw = typeof input === "string" ? input : (input && input.url) || "";
    let pathname = "";
    try { pathname = new URL(raw, window.location.href).pathname; } catch (err) { pathname = ""; }
    if (pathname === "/api" || pathname.startsWith("/api/")) return route(input, init);
    return originalFetch(input, init);
  };

  function fixDemoAssetPaths(root) {
    if (!root || !root.querySelectorAll) return;
    root.querySelectorAll('img[src^="/alert-state-"]').forEach((img) => {
      const value = img.getAttribute("src");
      if (value) img.setAttribute("src", value.slice(1));
    });
  }
  const assetObserver = new MutationObserver(() => fixDemoAssetPaths(document));
  assetObserver.observe(document.documentElement, { childList: true, subtree: true });
  fixDemoAssetPaths(document);

  function watchOverlayCopyStatus() {
    const statusEl = document.getElementById("connection-overlay-status");
    if (!statusEl) return;
    const rewrite = () => {
      if (statusEl.textContent.includes("Paste it into the OBS Browser source")) {
        statusEl.textContent = "Demo preview URL copied. Use the full StreamKit app for a live OBS overlay.";
      }
    };
    new MutationObserver(rewrite).observe(statusEl, { childList: true, characterData: true, subtree: true });
    rewrite();
  }

  function addBanner() {
    fixDemoAssetPaths(document);
    watchOverlayCopyStatus();
    document.body.classList.add("demo-mode");
    const banner = document.createElement("div");
    banner.className = "demo-banner";
    banner.setAttribute("role", "note");
    banner.innerHTML = '<span class="demo-pill">DEMO</span><strong>Interactive StreamKit demo</strong><span class="demo-banner-note">Synthetic data · no local server or real credentials</span><span class="demo-banner-links"><a href="../">Project site</a><a href="https://github.com/saftman/streamkit" rel="noopener">Source</a></span>';
    document.body.prepend(banner);
  }
  if (document.body) addBanner();
  else document.addEventListener("DOMContentLoaded", addBanner, { once: true });
  window.__STREAMKIT_DEMO__ = true;
})();
