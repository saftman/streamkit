# Architecture

StreamKit is a local-first toolkit for IRL streaming with OBS Studio and a MediaMTX relay. The runtime is a single Python package with no third-party Python runtime dependencies, a CLI, a local HTTP server with a browser dashboard, and optional local integrations with OBS WebSocket 5 and MediaMTX. There is no StreamKit account, cloud backend or telemetry.

You can open the editable diagram in [`assets/architecture.svg`](assets/architecture.svg) or the PNG in [`assets/architecture.png`](assets/architecture.png).

```mermaid
flowchart LR
    Encoder[IRL Pro] -->|SRT over Wi-Fi or VPN| Relay[MediaMTX on OBS PC]
    Encoder -. optional SRTLA .-> Gateway[Separate bonding receiver]
    Gateway -. private SRT read .-> OBS[OBS Studio]
    Relay -->|SRT loopback read| OBS
    OBS -->|Program output| Target[Chosen platform]
    Relay -. loopback API and metrics .-> Server[StreamKit local server]
    OBS -. scene discovery .-> Server
    Browser[Dashboard browser] <-->|state snapshot, SSE events, commands| Server
    CLI[streamkit CLI] --> Core[streamkit library modules]
    Server --> Core
    Core <--> Storage[(setup.json, dashboard-state.json, alerts, registry, analytics)]
```

See the [IRL Pro guide](guides/irl-pro.md) for private phone inputs, local playback and SRTLA backup boundaries.

## Runtime layers

- **Library modules (`streamkit/`)**: pure helpers and small state machines for ingest URLs, masking, presets, OBS payloads and probing, MediaMTX configuration, metrics, alerts, reliability, scene logic, overlays and local storage. Most calculations do not open a network connection.
- **CLI (`streamkit/cli.py`)**: the `streamkit` command plus `streamkit-desktop`. It parses arguments, calls library functions and prints JSON or human-readable output. Errors go to stderr with an `error:` prefix.
- **Local server (`streamkit/server.py`)**: a Python standard-library `ThreadingHTTPServer`. It serves the static dashboard from `streamkit/web/`, state and event APIs, setup and alert APIs, server registry routes and overlay rendering. On a non-loopback bind it requires `STREAMKIT_DASHBOARD_TOKEN` and supports optional TLS.
- **Dashboard (`streamkit/web/`)**: plain HTML, CSS and JavaScript with no build step and no CDN requests. The browser gets a full state snapshot, subscribes to Server-Sent Events (SSE) and sends revision-checked commands to the local server. It stores an optional dashboard token in `sessionStorage` only, not in `localStorage`.
- **Optional local services**: MediaMTX provides the ingest relay and loopback API/metrics. OBS exposes obs-websocket 5 for probing and scene discovery. StreamKit installs neither; the operator runs them separately.

## Module map

| Module | Responsibility |
| --- | --- |
| `streamkit/cli.py` | CLI parser and dispatch, including `setup`, `overlay`, `relay`, `diagnose` and `dashboard` |
| `streamkit/server.py` | Local HTTP server, static dashboard, JSON APIs, SSE endpoint, auth and action-header checks |
| `streamkit/desktop.py` | Desktop launcher: starts the local server and opens the browser |
| `streamkit/state.py` | Authoritative dashboard state, revision ordering, commands, SSE event history and local state persistence |
| `streamkit/setup.py` | Guided setup configuration, private setup store, validation, verification, diagnostics, safe export and relay YAML rendering |
| `streamkit/ingest.py` | Parse and mask RTMP(S), SRT and SRTLA ingest URLs |
| `streamkit/twitch_irc.py` | Offline Twitch IRC line parser and PRIVMSG normalization |
| `streamkit/presets.py` | Landscape and portrait bitrate presets, audio overhead and ingest ceiling checks |
| `streamkit/obs.py` | obs-websocket 5 Identify payloads, connection URLs and BRB scene collection generation |
| `streamkit/obs_probe.py` | Real obs-websocket 5 handshake, optional authentication and scene discovery |
| `streamkit/relay_config.py` | MediaMTX relay configuration model and YAML rendering |
| `streamkit/bitrate.py` | Bitrate from monotonic byte counters and MediaMTX Prometheus inbound-byte samples |
| `streamkit/metrics.py` | Truthful metric readings marked `measured`, `estimated` or `unavailable`, plus MediaMTX/FFmpeg/resource parsers |
| `streamkit/health.py` | Local server health, platform and resource information |
| `streamkit/alerts.py` | Alert types, cooldowns, deduplication, local store and dashboard notification channel |
| `streamkit/reliability.py` | Connection/recovery state machine, source failover, restart policy and saved-state recovery |
| `streamkit/scene_engine.py` | Scene switching rules, hysteresis, transitions and obs-websocket request payloads |
| `streamkit/automation.py` | Event-based automation rules and planned-action helpers (library support; live OBS control is not wired yet) |
| `streamkit/overlays.py` | Render self-contained HTML Browser Source overlays for BRB, offline and low-bitrate states |
| `streamkit/encoders.py` | Documented encoder compatibility profiles for OBS, Moblin, Larix and BELABOX |
| `streamkit/servers.py` | Local registry of documented components such as encoders and relays |
| `streamkit/analytics.py` | SQLite session and incident storage plus JSON/CSV export helpers |
| `streamkit/diagnostics.py` | Installation and environment diagnostic reports |
| `streamkit/registry.py` | Metadata registry for discoverable tools |
| `streamkit/watchdog.py` | Stream-drop state machine for show/hide BRB decisions |
| `streamkit/web/` | Dashboard HTML/CSS/JavaScript, connection overlay page and local SVG assets |
| `scripts/` | Release tooling and repository automation (`assignment.py`, `claim_expiry.py`, `pr_labels.py`, `update_contributors.py`, `release/`) |
| `tests/` | Python `unittest` suites, Node Alerts UI fixture and optional Playwright Chromium smoke test |

## Data flow

1. **CLI and setup:** `streamkit setup` asks for deployment and encoder details, validates values and stores them through `SetupStore`. `streamkit setup relay` renders a MediaMTX YAML config. `streamkit setup verify` and the OBS probe only contact endpoints configured by the operator. Safe exports and diagnostic reports are redacted.
2. **Dashboard startup:** `streamkit dashboard` starts the local server, loads setup/state/registry/alert stores and optionally starts local MediaMTX monitoring. The browser requests `GET /api/state`, subscribes to `/api/events` and receives `snapshot`, incremental `state` and `heartbeat` events.
3. **Command flow:** the browser sends `POST /api/state/command` with the current `expected_revision`, an optional idempotency `command_id` and the required `X-Streamkit-Action` header. The server accepts, rejects with HTTP 409 or confirms the change, then broadcasts the new revision. The UI never shows a command as confirmed before the server accepts it.
4. **Monitoring:** the server reads MediaMTX's loopback API and Prometheus metrics when reachable. Values are labelled by quality; missing or stale data stays unavailable. Remote relay deployments show monitoring as unavailable by default, or can opt in to `tunnel_monitoring` on a local loopback port (`tunnel_api_port`) forwarded over SSH.

### Remote relay metrics over a local SSH tunnel

When MediaMTX runs on a remote host (such as a VPS or home server) and StreamKit runs on your studio computer, keep the MediaMTX API bound to loopback on the relay host and forward it locally:

- **Relay host:** runs `mediamtx mediamtx.yml` with the MediaMTX API listening only on `127.0.0.1:9997` (never exposed publicly).
- **Studio / StreamKit host:** runs the SSH client, `streamkit dashboard`, and OBS Studio. Forward a local loopback port to the relay's loopback API, for example:
  ```sh
  ssh -N -L 19997:127.0.0.1:9997 <user>@<relay-host>
  ```
- **Opt-in configuration:** enable `tunnel_monitoring` with `tunnel_api_port: 19997` in setup. StreamKit probes only `http://127.0.0.1:19997/v3/paths/list`, displays `Local SSH tunnel` as the measurement source, and clears stale bitrate samples if the tunnel moves or disconnects.
- **Privacy and separation:** no SSH keys, credentials, or private relay URLs appear in the dashboard renderer or logs. Direct remote WebSocket access and the authenticated overlay (`STREAMKIT_OVERLAY_TOKEN`) remain separate.
5. **OBS:** the setup wizard and dashboard run a real obs-websocket 5 probe and can list scenes. Live scene switching, stream start/stop and encoder control are not connected yet; disabled controls and planned modules say so explicitly.

## Local storage

Default paths are under `~/.streamkit/` and can be overridden with CLI options:

| File | Purpose | Notes |
| --- | --- | --- |
| `setup.json` | Deployment, ingest URLs, stream key and OBS connection settings | Private setup file; mode `0600` where supported. Secrets are masked in snapshots, safe exports and diagnostics. |
| `dashboard-state.json` | Automation preferences, target selection and dashboard settings | Private local state; mode `0600` where supported. |
| `alerts.json` | Local alert store and acknowledgements | Read/written by the local alert API. |
| `servers.json` | Registered components shown in the dashboard | No credentials; component metadata only. |
| Analytics SQLite database | Local session and incident history | Library storage; dashboard history wiring is tracked in issue #51. |

The generated `mediamtx.yml` can contain forward stream keys, so keep it private. Stream keys and OBS passwords are never stored in browser `localStorage`.

## Integration boundaries

- SRTLA needs an external SRTLA receiver/gateway that outputs plain SRT; StreamKit does not bundle one.
- MediaMTX and OBS are separate installations. OBS probe tests work against a local obs-websocket 5 endpoint; no physical encoder or phone is required for the deterministic test suite.
- Remote dashboard access uses `STREAMKIT_DASHBOARD_TOKEN` and optional TLS. A separate opt-in `STREAMKIT_OVERLAY_TOKEN` lets an OBS Browser Source read only connection status and bitrate from `/api/overlay/connection`; it cannot call dashboard-control APIs. The server validates the `Host` header and sends browser security headers on every response.
- Alert delivery is local to the dashboard. Chat, email, push and webhook channels remain extension points.

## Where to make changes

- New CLI command: `streamkit/cli.py`, with library logic in a focused module and tests in `tests/`; see [`adding-a-command.md`](adding-a-command.md).
- Dashboard page or behavior: `streamkit/web/index.html`, `styles.css` and `app.js`; run `node --check streamkit/web/app.js` and the Node UI fixtures.
- State, commands or SSE: `streamkit/state.py` and `streamkit/server.py`; keep revision and action-header tests passing.
- Setup, relay config, ingest, presets or watchdog: their matching module plus focused tests. Keep the runtime standard-library only.
- Repository automation: `scripts/` and `.github/workflows/`; follow permissions, concurrency and untrusted-input rules in [`CONTRIBUTING.md`](../CONTRIBUTING.md).
