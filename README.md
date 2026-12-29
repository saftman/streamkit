# StreamKit

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo/png/streamkit-lockup-on-dark-512.png">
    <img src="docs/assets/logo/png/streamkit-lockup-on-light-512.png" width="280" alt="StreamKit Handoff logo and wordmark">
  </picture>
</p>

[![Latest release](https://img.shields.io/github/v/release/saftman/streamkit?label=release)](https://github.com/saftman/streamkit/releases)
[![CI](https://github.com/saftman/streamkit/actions/workflows/ci.yml/badge.svg)](https://github.com/saftman/streamkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![Good first issues](https://img.shields.io/badge/contributions-good%20first%20issues-7057ff.svg)](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22good+first+issue%22)
[![GitHub stars](https://img.shields.io/github/stars/saftman/streamkit?label=stars)](https://github.com/saftman/streamkit/stargazers)
[![Contributors](https://img.shields.io/github/contributors/saftman/streamkit?label=contributors)](CONTRIBUTORS.md)

**Your PC. Your Stream. Your Rules.** The free, open-source, self-hosted IRL streaming toolkit. No subscriptions. No mandatory cloud. No account required.

**Run an IRL stream from your phone or backpack rig.** Set up a MediaMTX relay, check the incoming bitrate and discover OBS scenes from one local dashboard.

[Try the interactive browser demo](https://saftman.github.io/streamkit/demo/) — the real dashboard interface with synthetic data, no install needed.

[Download StreamKit](https://github.com/saftman/streamkit/releases) &middot; [First stream](docs/guides/first-stream.md) &middot; [Local demo](docs/guides/local-test-stream.md) &middot; [Contributor quickstart](docs/quickstart.md) &middot; [Find a first issue](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22good+first+issue%22) &middot; [Discussions](https://github.com/saftman/streamkit/discussions)

![StreamKit dashboard showing local stream health, relay bitrate and OBS connection](docs/screenshots/dashboard-desktop.png)

*Preview with synthetic test services. [More screens and mobile view](#screenshots).*

[Brand kit, design previews and attribution](docs/assets/logo/README.md)

**Known limits** &middot; The dashboard can probe OBS and show measurements from a configured relay. Live scene switching and encoder control remain unavailable. Read the [known limitations](#known-limitations) before using it on air.

## Why StreamKit

- **Local and private by design.** No StreamKit account, no cloud service and no telemetry. Secrets stay in a private local setup file and are masked in logs, exports, diagnostics and state snapshots.
- **Honest data, not demo numbers.** Monitoring values are labelled `measured`, `estimated` or `unavailable`, with a source and reason. Unconnected controls are clearly disabled instead of simulated.
- **One toolkit for the IRL chain.** Parse and mask RTMP/SRT/SRTLA URLs, generate a MediaMTX relay config, get bitrate presets, probe OBS WebSocket 5, build BRB scene collections and run a stream-drop watchdog.
- **Easy to run and easy to extend.** Pure Python standard library, no runtime dependencies and standalone desktop builds for Windows, Linux and macOS. Good first issues are reserved for new contributors.

## How it works

![StreamKit architecture: encoders feed a MediaMTX relay, which forwards to a streaming target; the local StreamKit dashboard configures and monitors the relay and probes OBS](docs/assets/architecture.png)

Your encoder publishes RTMP, SRT or SRTLA to a MediaMTX relay that StreamKit helps configure. The relay forwards to Twitch, YouTube or a custom target. The local StreamKit dashboard reads the relay's loopback API for measured bitrate and health, probes OBS over obs-websocket 5 and keeps setup, alerts and automation preferences in sync. You can also open the editable [SVG version](docs/assets/architecture.svg).

## Download

Download StreamKit for your platform from [GitHub Releases](https://github.com/saftman/streamkit/releases). The standalone builds include Python. Choose the **desktop** archive to launch the dashboard by double-clicking or a **portable** archive for terminal commands and scripts.

### Desktop version — no CLI needed

Start the dashboard by double-clicking the app. It starts a local server and opens your browser automatically.

| Platform | Asset | How to start |
| --- | --- | --- |
| Windows x64 | `*-windows-x64-desktop.zip` | Extract and double-click `StreamKit.exe`. |
| Linux x64 | `*-linux-x64-desktop.tar.gz` | Extract and double-click `StreamKit` or `StreamKit.desktop` (choose **Allow launching** if asked). |
| macOS arm64 | `*-macos-arm64-desktop.zip` | Extract and open `StreamKit.app`. |

See [StreamKit Desktop](docs/desktop.md) for details. Desktop builds are unsigned: Windows SmartScreen may warn you, and macOS may block the app until you allow it in **System Settings → Privacy & Security**. Verify the file against `SHA256SUMS.txt` before running it.

### CLI version — terminal and scripts

The CLI versions stay available as separate downloads. Windows:

1. Download the Windows x64 `-portable.zip` or standalone `.exe` from [GitHub Releases](https://github.com/saftman/streamkit/releases).
2. Extract the ZIP (or put the `.exe` in any folder).
3. Run it from a terminal:

   ```powershell
   .\streamkit.exe --version
   .\streamkit.exe dashboard
   ```

On Linux or macOS, extract the `-portable.tar.gz` for your platform and run these commands inside the extracted folder.

```bash
./streamkit --version
./streamkit dashboard
```

macOS CLI binaries are not notarized by Apple. Allow the app in **System Settings → Privacy & Security** only after you verified the checksum.

### From source (Python 3.9+)

Use a virtual environment and install this checkout. Use the Git tag on the release page if you want to build a specific release.

```bash
git clone https://github.com/saftman/streamkit.git
cd streamkit
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in Windows PowerShell or `source .venv/bin/activate` in bash. Then run

```bash
python -m pip install .
streamkit --version
streamkit dashboard
```

Use `python -m pip install -e .` for development. The runtime uses only the Python standard library. Run `streamkit-desktop` to open the dashboard in your browser. For a short Windows, Linux and macOS walkthrough, use the [contributor quickstart](docs/quickstart.md). You can preview the dashboard without OBS or MediaMTX with `python -m streamkit dashboard`; pages that need live data show unavailable states.

The PyPI package named `streamkit` belongs to a separate project. Use the source checkout or GitHub Releases for this toolkit.

To install without Git, download the `.whl` and `SHA256SUMS.txt` from the same release. Verify the wheel and follow the exact install command in the release notes.

## Screenshots

Screenshots of the current dashboard, captured with local demo data from synthetic relay and OBS test services. No real stream keys, tokens or account names are visible.

<details>
<summary>Explore setup, OBS, controls, sources, settings and mobile</summary>

![StreamKit Live Control](docs/screenshots/live-control-desktop.png)

![StreamKit OBS Control](docs/screenshots/obs-control-desktop.png)

![StreamKit First-run setup](docs/screenshots/setup-wizard-desktop.png)

![StreamKit Stream Sources](docs/screenshots/stream-sources-desktop.png)

![StreamKit Settings with ingest endpoint fields](docs/screenshots/settings-desktop.png)

<img src="docs/screenshots/dashboard-mobile.png" alt="StreamKit dashboard on a phone" width="280">

</details>

The dashboard renders real local backend state and measured monitoring data. Controls that are not connected yet, such as live OBS scene switching, are labelled and disabled instead of simulated.

## Features

- **StreamKit Connect** (source build, after v1.0.0) (`streamkit connect` and `GET /api/connect`): checks local IPv4/IPv6 addresses, installed tools and local port availability, then explains which connection mode can work: local PC, local network, direct internet connection, WireGuard VPN or an optional self-hosted relay. Remote encoder URLs never use localhost, stream keys stay masked unless `--reveal` is passed, and the public IP lookup is opt-in. See [StreamKit Connect](docs/guides/streamkit-connect.md).
- **Managed MediaMTX** (source build, after v1.0.0) (`streamkit manage`): downloads the official MediaMTX release, verifies its SHA-256 checksum before extraction, writes the relay config from saved setup and starts, checks or stops the process with a private PID file. A foreign process is never stopped.
- **First-run setup wizard** (`streamkit setup` and dashboard **Setup** page): six guided steps for deployment (local, home server, VPS, hybrid), source (smartphone, hardware encoder, OBS, custom SRT/RTMP), ingest settings with copyable masked endpoints, OBS WebSocket connection test and scene discovery, automation scenes/thresholds/recovery delay, and verification. Saves progress, shows clear errors and troubleshooting, validates configuration, stores secrets privately and masks them in the UI. Includes safe configuration export, redacted diagnostic reports and generated MediaMTX config download. See the [setup guides](docs/guides/first-stream.md).
- **OBS WebSocket 5 probe** (`streamkit.obs_probe`): real handshake, optional SHA-256 authentication and `GetSceneList` request with clear error codes for connection refused, timeout, authentication required/failed, TLS and protocol errors. Passwords are never returned in responses.
- **Web dashboard** (`streamkit dashboard`): a premium dark control interface with an original design system and original stroke icons. Pages: Overview, Live Control, Ingest Servers, OBS Control, Scene Automation, Network Monitoring, Stream Sources, Alerts, Recordings, Plugins, Deployment, Diagnostics, Settings and First-run setup. Displays real backend state: MediaMTX path readiness and byte-counter bitrate when the local relay API is reachable, OBS probe status and discovered scenes, alerts, server resources and synced activity. Unavailable or unconnected features (remote stream start/stop, live OBS scene switching, recordings, plugins) are shown honestly with no invented values. Includes a dedicated mobile control dock (health, bitrate, scene, BRB/Live/Auto, controls sheet, alerts, reconnect), confirmed quick controls (BRB, Live, return to automatic, automation enable/disable, stream target) and keyboard shortcuts (`B`, `L`, `A`, `G`, `R`, `?`, `Esc`).
- **Authoritative real-time sync** (`streamkit.state`): the local StreamKit server is the single source of truth for dashboard clients. `GET /api/state` returns a full snapshot; `GET /api/events` streams SSE events (`snapshot`, incremental `state`, `heartbeat`) with revision ordering, replay via `Last-Event-ID`/`since`, fresh-snapshot recovery after gaps, duplicate suppression and heartbeat monitoring. `POST /api/state/command` requires the current `expected_revision` and optional `command_id` (idempotency), returns HTTP 409 with the latest state on conflicts and requires `X-Streamkit-Action: state:write`. Automation enable/override and stream-target preferences persist in a private local state file; setup saves, OBS probes, alert acknowledgements and server registry changes also bump the synced revision. The UI shows reconnect/stale states, keeps the last confirmed state during disconnects and never shows a command as successful before server confirmation.
- **Remote access protection**: non-loopback dashboard binding requires `STREAMKIT_DASHBOARD_TOKEN` (at least 16 characters). API and SSE requests accept `Authorization: Bearer <token>` or `X-Streamkit-Token`; static assets stay readable so the UI can show its sign-in prompt. Optional `--tls-cert` and `--tls-key` serve HTTPS, and the server warns when a non-loopback binding runs without TLS. The dashboard stores a token only in browser session storage.
- **Read-only OBS overlay access**: on an authenticated dashboard, set a separate `STREAMKIT_OVERLAY_TOKEN` (at least 16 characters, different from the dashboard token) to let an OBS Browser Source show connection warnings. The overlay page reads the token from the URL fragment (`#token=...`) and sends it in `X-Streamkit-Overlay-Token` only to the read-only status endpoint. The overlay token cannot call dashboard-control APIs, and responses contain only connection status and bitrate. Remove `STREAMKIT_OVERLAY_TOKEN` and restart to disable access. Use HTTPS or a trusted TLS tunnel for remote connections.
- **Ingest URL parsing** for `rtmp://`, `rtmps://`, `srt://` and `srtla://` with default ports (1935, 443, 6000, 5000), SRT `mode`/`latency`/`streamid` support and clear `ValueError` messages.
- **Log-safe masking** of stream keys, URL passwords, SRT `streamid`/`passphrase` values and secret RTMP query parameters (`key`, `token`, etc.), so you can paste URLs into logs, issues or chat without leaking secrets.
- **Bitrate presets** from 720p30 to 2160p60, including 720p60, 900p30, 1440p30 and 1080p120, with audio included and ingest-ceiling warnings that keep 10% headroom. Presets are general encoder targets, not platform guarantees.
- **Portrait and square presets** for phone-only and square streams: `streamkit presets 1920 30 --portrait` recommends `1080p30-portrait` (4500 kbps) or `1080p60-portrait` (6500 kbps); `streamkit presets 1080 30 --square` recommends `1080p30-square` (4000 kbps) or `1080p60-square` (6000 kbps).
- **obs-websocket 5 helpers**: build Identify payloads (op 1), including the SHA-256 + Base64 authentication string, and obs-websocket URLs.
- **BRB scene collection generator**: creates an OBS Scene Collection JSON with `Live` and `BRB` scenes (text + optional image source).
- **Stream-drop watchdog**: read heartbeats with `streamkit watchdog` and emit show/hide BRB actions. Use `--silence-timeout SECONDS` to detect stalled heartbeat producers. [Heartbeat reference](docs/watchdog.md#detect-a-silent-producer)
- **Twitch IRC parser** (`streamkit.twitch_irc`): an offline parser for IRCv3 tags, Twitch tag escapes, PING/numeric lines and normalized PRIVMSG fields (channel, user, display name, badges, message, emote IDs). No sockets or OAuth.
- **OBS Browser Source overlays** (`streamkit overlay` and dashboard **Overlays** page): preview and export self-contained HTML overlays for BRB, offline and low-bitrate messages. No network connection is needed to preview or export them.
- **Self-hosted relay config generator** (`streamkit relay`): turns a JSON spec into a reviewed MediaMTX YAML config with RTMP and SRT ingest, multiple publisher paths, per-path SRT publish passphrases, RTMP/SRT/RTSP forward destinations, API and Prometheus metrics on loopback, and RTSP, HLS, WebRTC, MoQ, UI and playback disabled. It refuses to overwrite an existing file unless `--force` is given, sets private file permissions where supported, and prints only a redacted endpoint summary.
- **Real bitrate and metrics helpers** (`streamkit.bitrate`): `BitrateMonitor` computes kbps from monotonic cumulative byte counters, returns `None` until two real samples exist, reports stale data and rejects backwards counters. `path_inbound_bytes()` reads MediaMTX `paths_bytes_received` Prometheus metrics and returns `None` when no real sample exists. No values are fabricated.
- **Automatic IRL scene-switching engine** (`streamkit.scene_engine`): configurable `starting_soon`, `live`, `low_bitrate`, `connection_lost`, `reconnecting`, `brb` and `stream_ended` states, OBS scene mappings, bitrate thresholds with hysteresis, transition and recovery delays, manual overrides and history. `SceneTransition.obs_request()` produces an obs-websocket 5 `SetCurrentProgramScene` payload; sending it over a live OBS connection is a separate integration.
- **Encoder compatibility profiles** (`streamkit encoders`): source-backed protocol profiles for OBS Studio, Moblin, Larix Broadcaster, BELABOX and generic RTMP/SRT encoders. Profiles separate documented encoder protocols from the protocols the generated relay accepts directly (RTMP and SRT).
- **Truthful IRL monitoring** (`streamkit.metrics`): every reading is labelled `measured`, `estimated` or `unavailable` with a source and reason. Covers incoming/outgoing bitrate, stream availability, frame rate, packet loss, latency, jitter, dropped frames, connection duration, reconnection count, server CPU, memory and network throughput. Missing or stale data never becomes a number; unsupported counters (for example SRT jitter in MediaMTX or network counters on Windows) are reported as unavailable.
- **IRL reliability engine** (`streamkit.reliability`): connection state machine (`stopped`, `starting`, `live`, `degraded`, `reconnecting`, `failover`, `brb`), watchdog timeout, configurable failure thresholds, recovery/failover/failback delays, ingest source failover, scene fallback and optional backup video plan, OBS/service availability handling, service restart policies with backoff and give-up, duplicate alert prevention, manual scene/source override, scene dwell protection against rapid OBS switching, and saved-state recovery after an application restart. It never switches state or alerts on unavailable or estimated values. Failover switches to another ingest source; it is not network bonding.
- **Extensible alerts** (`streamkit.alerts`): stream disconnected, low bitrate, reconnected, high resource usage and service unavailable alerts, with per-type cooldowns, duplicate suppression, error isolation between channels and persistent local storage. Local dashboard notifications are stored by the dashboard alert API (`GET /api/alerts`, `POST /api/alerts/ack`). Additional notification integrations (chat, email, mobile push, webhooks) are left as separate channel implementations for external contributors.

## Supported platforms

| Platform | Standalone binary | Source / pip install |
| --- | --- | --- |
| Windows 10/11 x64 | Yes: desktop ZIP, portable ZIP and standalone `.exe` | Yes (Python 3.9+) |
| Linux x64 | Yes: desktop and portable `.tar.gz` (built and smoke-tested by the release workflow) | Yes (Python 3.9+) |
| macOS arm64 | Yes: desktop `.zip` and portable `.tar.gz` (built and smoke-tested by the release workflow) | Yes (Python 3.9+) |

Standalone binaries bundle Python 3.11 and need no separate Python installation. CI runs the unit tests on Ubuntu with Python 3.9–3.13; the release workflow runs the full test suite and smoke-tests every built binary without a Python environment.

## CLI examples

```bash
streamkit --version
# Check the installed CLI and assets before setup
streamkit diagnose
streamkit dashboard --port 8765
streamkit parse "srt://gw.example.com:6000?streamid=publish/live&latency=150"
streamkit mask "rtmp://live.example.com/live/supersecretkey"
# Structured output with a masked target
streamkit parse --mask "rtmp://example.org/live/sample-key"
# Batch mode: one URL per line, one JSON object per URL on stdout
streamkit parse --batch urls.txt
streamkit mask --batch - < urls.txt
streamkit presets 1080 60 --max-kbps 7500
streamkit presets 720 60
streamkit presets 1920 30 --portrait
streamkit presets 1080 30 --square
streamkit brb --text "Be right back" --image C:/overlays/brb.png --out brb.json
# Generate a standalone OBS Browser Source
streamkit overlay brb --text "Back in five" --out brb.html
# Source builds after v1.0.0, with a saved setup
streamkit connect --scenario remote
streamkit manage install
streamkit manage configure --out mediamtx.yml
streamkit manage start --config mediamtx.yml
streamkit manage status
streamkit manage stop
printf '0 ok\n6 fail\n11 fail\n' | streamkit watchdog --drop-after 5
streamkit encoders --ingest srt
streamkit encoders moblin
streamkit relay relay.json --out mediamtx.yml
streamkit setup
streamkit setup show
streamkit setup verify
streamkit setup diagnose --verify --out diagnostic.json
streamkit setup export --out setup-export.json
streamkit setup relay --out mediamtx.yml
streamkit mediamtx --url http://127.0.0.1:9997 paths
streamkit mediamtx --url http://127.0.0.1:9997 srt --json
```

`streamkit mediamtx` queries `/v3/paths/list`, `/v3/srtconns/list`, or `/v3/rtmpconns/list` (supporting `MEDIAMTX_API_USER` and `MEDIAMTX_API_PASSWORD` without printing credentials). Example JSON output:

```json
{
  "target": "paths",
  "items": [
    {
      "name": "main",
      "ready": true,
      "bytes_received": 1024000,
      "bytes_sent": 512000,
      "reader_count": 1,
      "source_type": "srtConn"
    }
  ]
}
```

`streamkit setup` runs the interactive wizard. `streamkit setup --answers answers.json` runs it non-interactively. `streamkit setup show --reveal` prints real ingest URLs; keep that output private. `streamkit setup` and the dashboard Setup page share `~/.streamkit/setup.json` (override with `--config` or `streamkit dashboard --setup-path`).

Run `streamkit dashboard --host 127.0.0.1 --port 8765` for local use. Use `--registry-path`, `--alert-path`, `--setup-path` and `--state-path` to choose local data files. Access from another device requires `STREAMKIT_DASHBOARD_TOKEN` (at least 16 characters) and a non-loopback bind. Use HTTPS with `--tls-cert` and `--tls-key`, or a trusted TLS tunnel. When a reverse proxy or custom DNS name sends a different `Host` header, pass that name with `--allowed-host dashboard.example` (repeatable, without a port). The dashboard accepts the bind host and the connection's local IP by default. See [OBS configuration](docs/guides/obs-configuration.md#add-automatic-bitrate-warnings) for a separate, read-only overlay token and [troubleshooting](docs/guides/troubleshooting.md#monitor-a-remote-relay-through-ssh) for read-only relay monitoring over a local SSH tunnel.

## Guides

- [First IRL stream](docs/guides/first-stream.md)
- [Contributor quickstart](docs/quickstart.md)
- [Frequently asked questions](docs/faq.md)
- [Architecture and module map](docs/architecture.md)
- [Windows home hosting](docs/guides/windows-home-hosting.md)
- [Linux VPS hosting](docs/guides/linux-vps-hosting.md)
- [Docker installation status](docs/guides/docker.md)
- [OBS configuration](docs/guides/obs-configuration.md)
- [Smartphone encoder setup](docs/guides/smartphone-encoder.md)
- [Troubleshooting connection problems](docs/guides/troubleshooting.md)
- [StreamKit Connect](docs/guides/streamkit-connect.md)
- [Ingest URL reference](docs/ingest-urls.md)
- [Bitrate preset reference](docs/presets.md)
- [Watchdog heartbeat reference](docs/watchdog.md)

`streamkit parse` prints raw URL parts, including the stream key. Use `streamkit mask` for a URL or `streamkit parse --mask` for JSON. Inspect hostnames and visible suffixes before sharing.

### Batch mode

`parse --batch FILE` and `mask --batch FILE` read one ingest URL per line from `FILE`, or from stdin when `FILE` is `-`. Blank lines are skipped and every other line produces one JSON object on stdout:

```json
{"line": 1, "ok": true, "data": {"scheme": "srt", "host": "gw.example.com", "port": 6000, "target": "******/live", "mode": "caller", "latency_ms": 150}}
{"line": 2, "ok": false, "error": "invalid ingest URL"}
```

`parse --batch` always masks stream keys, streamids and passwords in `data`, and `mask --batch` returns the masked URL in `masked`. Error entries never repeat the input line or parser details. A summary line goes to stderr. Exit codes: `0` if every line succeeded, `1` if any line failed, `2` if the batch file cannot be read or the arguments are invalid.

A minimal `relay.json` for `streamkit relay`:

```json
{
  "advertise_host": "relay.example.com",
  "listen_host": "0.0.0.0",
  "rtmp_port": 1935,
  "srt_port": 8890,
  "srt_min_latency_ms": 120,
  "api_port": 9997,
  "metrics_port": 9998,
  "ingest": [
    {"name": "main", "forward": ["rtmp://live.example.com/app#stream-key"]},
    {"name": "backup", "srt_publish_passphrase": "replace-with-a-passphrase"}
  ]
}
```

`streamkit relay` writes the YAML file (which can contain forward stream keys, so keep it private) and prints a redacted JSON summary to stdout. StreamKit does not bundle MediaMTX: install MediaMTX (MIT license) separately and start it with `mediamtx mediamtx.yml`. The generated config was validated with MediaMTX v1.23.0 `--validate-conf` and tested with local FFmpeg-generated RTMP and SRT streams.

## Library examples

```python
from streamkit.ingest import parse_ingest, mask_ingest
from streamkit.presets import recommend_preset, recommend_portrait_preset, check_ceiling
from streamkit.obs import identify_payload, brb_scene_collection
from streamkit.watchdog import StreamWatchdog
from streamkit.bitrate import BitrateMonitor, path_inbound_bytes
from streamkit.relay_config import IngestPath, RelayConfig, publish_endpoints
from streamkit.scene_engine import SceneSwitcher, SceneSwitcherConfig
from streamkit.alerts import AlertConfig, AlertManager, AlertStore, DashboardAlertChannel
from streamkit.reliability import ReliabilityConfig, ReliabilityEngine

ingest = parse_ingest("rtmp://live.example.com/live/key")
print(ingest.host, ingest.port, mask_ingest("rtmp://live.example.com/live/key"))

preset = recommend_preset(1080, 60)
print(preset.name, preset.total_kbps, check_ceiling(preset.total_kbps, 7500))
print(recommend_portrait_preset(30).name)

hello = {"rpcVersion": 1, "authentication": {"salt": "...", "challenge": "..."}}
print(identify_payload(hello, password="..."))

dog = StreamWatchdog(drop_after_s=5, recover_after_s=3)
dog.update(now=10.0, ok=False)
action = dog.update(now=15.0, ok=False)  # "show_brb" after 5 s of failures

monitor = BitrateMonitor(window_s=5.0, stale_after_s=3.0)
monitor.update(0.0, 1000)               # None: one real sample is not enough
print(monitor.update(2.0, 251000))      # 1000.0 kbps from real byte counters

relay = RelayConfig(ingest=(IngestPath("main", ("rtmp://live.example.com/app#stream-key",)),))
print(publish_endpoints(relay)[0]["srt_url"])

switcher = SceneSwitcher(SceneSwitcherConfig(low_bitrate_kbps=1000))
switcher.start(0.0)
switch = switcher.on_bitrate(1.0, 2000)  # transitions to the "Ingest" scene
print(switch.to_scene, switch.obs_request())

alert_store = AlertStore("alerts.json")
engine = ReliabilityEngine(
    ReliabilityConfig(primary_source="main", backup_sources=("backup",), min_scene_interval_s=5.0),
    alerts=AlertManager(AlertConfig(cooldown_s=30), [DashboardAlertChannel(alert_store)]),
)
engine.start(1000.0)
engine.on_mediamtx(1001.0, paths_payload={"items": [{"name": "main", "ready": True}]})
print(engine.snapshot(1002.0)["state"], engine.snapshot(1002.0)["metrics"]["jitter_ms"]["quality"])
```

## Tests

```bash
python -m unittest discover -s tests -v
```

The relay integration test is optional and skipped by default. Point it at MediaMTX and FFmpeg binaries to run real local streaming checks:

```bash
STREAMKIT_MEDIAMTX_BIN=/path/to/mediamtx STREAMKIT_FFMPEG_BIN=/path/to/ffmpeg \\
  python -m unittest tests.test_irl_integration -v
```

That test starts two local relay instances from generated configs, publishes FFmpeg-generated RTMP and passphrase-protected SRT test streams, checks forwarding and real metrics-derived bitrate, and confirms paths go offline when the encoders stop. It uses synthetic test streams, not physical encoders, phones or bonded cellular hardware.

The reliability integration test uses the same binaries and is also skipped by default:

```bash
STREAMKIT_MEDIAMTX_BIN=/path/to/mediamtx STREAMKIT_FFMPEG_BIN=/path/to/ffmpeg \\
  python -m unittest tests.test_reliability_integration -v
```

It publishes a generated RTMP main stream and a generated SRT backup stream into a local MediaMTX relay, feeds real MediaMTX telemetry into `ReliabilityEngine`, kills the main encoder to simulate a sudden interruption, and checks that disconnect detection, source failover, backup telemetry and failback after the encoder restarts happen. It prints the measured recovery times for that run; those are observations from local synthetic streams, not a benchmark or a guarantee.

Release tooling can be tested with a Python 3.11 environment:

```bash
python scripts/release/release_meta.py v1.0.0
python -m pip install "pyinstaller==6.22.3"
python -m PyInstaller --clean --noconfirm --distpath dist --workpath build/pyinstaller scripts/release/streamkit.spec
python scripts/release/smoke_test.py dist/streamkit.exe
```

## Known limitations

- **The dashboard shows confirmed state, and some controls are still not connected.** OBS Control probes and lists real scenes. Live switching and encoder start/stop are still planned. Relay measurements require a local MediaMTX API or an opt-in loopback SSH tunnel. The History page reads stored sessions. Automatic session recording, recordings and plugin management are still planned.
- **Setup depends on MediaMTX and OBS.** The wizard generates and verifies configuration, starts no relay process and installs nothing. Server availability is checked only for local deployments because the MediaMTX API listens on loopback on the relay host; remote deployments show that check as skipped. OBS connectivity was tested against a local obs-websocket 5 test server, not a live OBS instance in the onboarding work. Physical encoders, phones and a real VPS were not tested.
- **Secrets in setup and the dashboard.** Stream keys and the OBS password are stored in the private setup file (`~/.streamkit/setup.json` by default, mode 0600 where supported). They are masked in regular state snapshots, safe exports and diagnostic reports. The Stream Sources page reveals full endpoints only after an explicit POST to `/api/setup/reveal` (requires `X-Streamkit-Action: setup:write`) and keeps the revealed values in memory for the session. `mediamtx.yml` still contains stream key path names and must stay private. Dashboard automation and target preferences are saved to the local state file (`~/.streamkit/dashboard-state.json` by default, or `--state-path`).
- **No QR setup generation and no Docker package yet.** Moblin (`moblin://` deep links) and Larix Broadcaster (Larix Grove) have app-side QR/deep-link import, but StreamKit does not generate QR codes. No official Docker image or Compose file is shipped; see [docs/guides/docker.md](docs/guides/docker.md).
- **Parsing and masking** are offline; no connection is opened.
- **BRB scene collection:** `streamkit brb` writes scene items inside `settings.items` in the `Live` and `BRB` scenes. The text source uses the Windows OBS source id `text_gdiplus_v2`. Import it in OBS via **Scene Collection → Import** and check the result in your OBS version.
- **Relay config is not a bundled media server.** StreamKit generates a config for MediaMTX, which you install and run separately. The generated config was validated with MediaMTX v1.23.0 and tested locally with FFmpeg 7.0.2 synthetic RTMP and SRT streams (including a passphrase-protected SRT path and forwarding to a second relay). It has **not** been tested with physical encoders, smartphones, bonded cellular networks or production traffic. Plain RTMP and SRT publisher ingest are generated; RTMPS ingest is not (it needs a TLS certificate), and MediaMTX does not terminate SRTLA directly.
- **SRTLA needs a gateway.** BELABOX always publishes through SRTLA to an SRTLA receiver, which then outputs plain SRT. Run a compatible SRTLA receiver and point its SRT output at the generated SRT ingest; StreamKit does not include an SRTLA server.
- **Scene switching is a library engine, not a live OBS controller.** `SceneSwitcher` and `ReliabilityEngine` map real measurements and connection events to OBS scenes and produce obs-websocket 5 requests, but the WebSocket transport and dashboard wiring are still open work. They never switch on fabricated, unavailable or estimated monitoring values; they switch only when you feed them real measurements.
- **Ingest source failover is not network bonding.** The reliability engine can switch between a primary and backup ingest source, but it does not combine multiple network paths into one bonded connection. True bonding needs a separate bonding solution; a single SRTLA path is also not bonding.
- **Alerts are local dashboard alerts only.** The server stores and acknowledges alerts (`GET /api/alerts`, `POST /api/alerts/ack` with `X-Streamkit-Action: alerts:write`) and the dashboard Alerts page lists and acknowledges them with sync. Alert delivery to external services such as chat, email, mobile push or webhooks is not included; alert integrations remain extension points for contributors.
- **The reliability engine is a library and backend module.** There is no `streamkit reliability` CLI command yet. It accepts real telemetry through adapters (`on_mediamtx`, `on_ffmpeg_progress`, `on_metrics`, `on_source_status`, `on_service_status`, `sample_resources`) and supplies OBS scene requests as payloads; a live OBS/WebSocket client still has to send them.
- **Server resource counters depend on the platform.** CPU and memory are measured from Linux `/proc` and Windows system APIs. Network throughput is measured on Linux only; on Windows it is reported as unavailable. SRT jitter is not exposed by MediaMTX and is reported as unavailable; RTMP telemetry has no packet loss, latency or jitter measurements.
- **Reliability tests use simulated events and synthetic streams.** Automated tests feed controlled timestamps and generated FFmpeg streams. Physical encoders, phones, bonded cellular networks and production traffic were not tested; the printed recovery times from the optional integration test are a single observed local run, not a benchmark.
- **Encoder profiles are documented compatibility, not certification.** Protocols were checked against official project documentation on 2026-12-25. Physical hardware and mobile apps were not tested here; verify your exact encoder model and version with the generated ingest URLs before relying on it.
- **Forward stream keys live in the generated YAML.** `streamkit relay` prints a redacted summary, but the MediaMTX config file itself can contain forward credentials. Keep it private and do not commit it.
- **No PyPI package, no auto-update, unsigned binaries.** The dashboard validates the request host and supports token authentication and HTTPS. Additional browser security headers are tracked in [#28](https://github.com/saftman/streamkit/issues/28). Keep the dashboard on the default loopback address for local use.
- [v1.0.0 release notes and workarounds](docs/releases/v1.0.0.md#known-limitations)

## Roadmap

The [release checks](https://github.com/saftman/streamkit/milestone/9) record verification for the first stable release; unverified platforms and security hardening remain open. See [the release checklist and roadmap](ROADMAP.md) for what counts as verified and which features are still planned.

## Contributing

- **New here?** Follow the [contributor quickstart](docs/quickstart.md), then pick a [first issue](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22good+first+issue%22) and comment with your plan. Wait for assignment before starting.
- **Want to review?** [Find a PR and check one thing you know well](docs/reviewing.md). A Windows run, keyboard check or docs walkthrough can help a reviewer spot problems before merge.
- **Trying StreamKit?** [Share your setup or ask what to try](https://github.com/saftman/streamkit/discussions/140). A short report about one confusing step can lead to a focused improvement.
- **Streamers and testers** can share a [test result](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22testing%22) with the build, operating system, steps and outcome. Leave out personal URLs, passwords and keys.
- **Designers and writers** can contribute an [annotated flow](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22design%22) or improve a [guide](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22documentation%22). A screenshot with a suggested change is a useful starting point.
- **Developers** can browse [help wanted](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22help+wanted%22) or try the [CLI walkthrough](docs/adding-a-command.md).

[Contributing guide](CONTRIBUTING.md) &middot; [Contributors](CONTRIBUTORS.md) &middot; [Code of conduct](CODE_OF_CONDUCT.md) &middot; [Private reporting](SECURITY.md) &middot; [Changelog](CHANGELOG.md)

StreamKit was accepted into Winter of Code Social 2026. See the [participant guide](docs/winter-of-code-social.md) for available issues and the contribution process.

## Support StreamKit

If StreamKit saves you time, star the repository or share [the first-stream guide](docs/guides/first-stream.md) with another streamer. A short report about where you got stuck helps us improve the next build.

## Contributors

### Core contributor team

- [Umar Taufiq (@umarcodes)](https://github.com/umarcodes) is StreamKit's volunteer Lead Designer. He designed the Handoff identity and the original GitHub social preview. [See the artwork and design notes](docs/assets/logo/README.md).

Thank you to everyone who contributed to StreamKit. This table is generated automatically from merged pull requests and their linked closing issues. See [CONTRIBUTORS.md](CONTRIBUTORS.md) for the full list and credit rules.

<!-- contributors:start -->
_Generated automatically from merged pull requests through 2026-12-29. "Issues patched" counts unique issues linked with closing references such as `Fixes #12`._

| Contributor | Merged PRs | Issues patched | Recent merged PRs |
| --- | ---: | ---: | --- |
| <img src="https://avatars.githubusercontent.com/u/80041584?u=334dda8db78468deb2e3dfd998b0c24eee0a6f8d&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/saftman">@saftman</a> | 58 | 23<br><sub><a href="https://github.com/saftman/streamkit/issues/257">#257</a>, <a href="https://github.com/saftman/streamkit/issues/242">#242</a>, <a href="https://github.com/saftman/streamkit/issues/241">#241</a>, <a href="https://github.com/saftman/streamkit/issues/212">#212</a>, <a href="https://github.com/saftman/streamkit/issues/205">#205</a> +18</sub> | <a href="https://github.com/saftman/streamkit/pull/270">#270</a> · <a href="https://github.com/saftman/streamkit/pull/268">#268</a> · <a href="https://github.com/saftman/streamkit/pull/265">#265</a> · <a href="https://github.com/saftman/streamkit/pull/264">#264</a> · <a href="https://github.com/saftman/streamkit/pull/261">#261</a> · +53 more |
| <img src="https://avatars.githubusercontent.com/u/252640096?u=be49339f80a9575138dcf9fdf70335e0f3a3c20a&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/elmehdibajji45-lang">@elmehdibajji45-lang</a> | 6 | 6<br><sub><a href="https://github.com/saftman/streamkit/issues/185">#185</a>, <a href="https://github.com/saftman/streamkit/issues/184">#184</a>, <a href="https://github.com/saftman/streamkit/issues/162">#162</a>, <a href="https://github.com/saftman/streamkit/issues/134">#134</a>, <a href="https://github.com/saftman/streamkit/issues/79">#79</a> +1</sub> | <a href="https://github.com/saftman/streamkit/pull/223">#223</a> · <a href="https://github.com/saftman/streamkit/pull/221">#221</a> · <a href="https://github.com/saftman/streamkit/pull/217">#217</a> · <a href="https://github.com/saftman/streamkit/pull/170">#170</a> · <a href="https://github.com/saftman/streamkit/pull/158">#158</a> · +1 more |
| <img src="https://avatars.githubusercontent.com/u/301678182?u=c9975a7a63c931c1b3e32b34098540db0a81a9b9&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/aaqilmohamedkt">@aaqilmohamedkt</a> | 3 | 3<br><sub><a href="https://github.com/saftman/streamkit/issues/26">#26</a>, <a href="https://github.com/saftman/streamkit/issues/4">#4</a>, <a href="https://github.com/saftman/streamkit/issues/3">#3</a></sub> | <a href="https://github.com/saftman/streamkit/pull/31">#31</a> · <a href="https://github.com/saftman/streamkit/pull/16">#16</a> · <a href="https://github.com/saftman/streamkit/pull/19">#19</a> |
| <img src="https://avatars.githubusercontent.com/u/90891533?u=17237af8f7c11255a2b9ea893dd9ab9a5a60a854&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/ShashankS1011">@ShashankS1011</a> | 3 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/33">#33</a>, <a href="https://github.com/saftman/streamkit/issues/32">#32</a></sub> | <a href="https://github.com/saftman/streamkit/pull/219">#219</a> · <a href="https://github.com/saftman/streamkit/pull/103">#103</a> · <a href="https://github.com/saftman/streamkit/pull/104">#104</a> |
| <img src="https://avatars.githubusercontent.com/u/362055748?v=4" width="32" height="32" alt=""> <a href="https://github.com/THEclaudi1">@THEclaudi1</a> | 3 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/65">#65</a>, <a href="https://github.com/saftman/streamkit/issues/41">#41</a></sub> | <a href="https://github.com/saftman/streamkit/pull/137">#137</a> · <a href="https://github.com/saftman/streamkit/pull/123">#123</a> · <a href="https://github.com/saftman/streamkit/pull/113">#113</a> |
| <img src="https://avatars.githubusercontent.com/u/119002276?u=4408042052326dda9e8cf748d0f2c5458ccacef2&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/codewithshreyasshetty">@codewithshreyasshetty</a> | 2 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/67">#67</a>, <a href="https://github.com/saftman/streamkit/issues/39">#39</a></sub> | <a href="https://github.com/saftman/streamkit/pull/193">#193</a> · <a href="https://github.com/saftman/streamkit/pull/152">#152</a> |
| <img src="https://avatars.githubusercontent.com/u/200830140?u=8a1a651f8ae159abfa853da0ded1c6687350c6c3&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/diyaahh-18">@diyaahh-18</a> | 2 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/175">#175</a>, <a href="https://github.com/saftman/streamkit/issues/68">#68</a></sub> | <a href="https://github.com/saftman/streamkit/pull/194">#194</a> · <a href="https://github.com/saftman/streamkit/pull/167">#167</a> |
| <img src="https://avatars.githubusercontent.com/u/254310963?u=6a5db1e4ece9cf1dd23287e24e3e6e28310012f1&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/Djekia">@Djekia</a> | 2 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/80">#80</a>, <a href="https://github.com/saftman/streamkit/issues/76">#76</a></sub> | <a href="https://github.com/saftman/streamkit/pull/227">#227</a> · <a href="https://github.com/saftman/streamkit/pull/225">#225</a> |
| <img src="https://avatars.githubusercontent.com/u/365357489?u=544bb31ff03709eeacb609f26410fc5395fc5c86&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/moaedsamer">@moaedsamer</a> | 2 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/6">#6</a>, <a href="https://github.com/saftman/streamkit/issues/5">#5</a></sub> | <a href="https://github.com/saftman/streamkit/pull/15">#15</a> · <a href="https://github.com/saftman/streamkit/pull/10">#10</a> |
| <img src="https://avatars.githubusercontent.com/u/4945049?u=8a270ac54527a43843bf2c2c8918ae1c3c87d683&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/umarcodes">@umarcodes</a> | 2 | 2<br><sub><a href="https://github.com/saftman/streamkit/issues/145">#145</a>, <a href="https://github.com/saftman/streamkit/issues/61">#61</a></sub> | <a href="https://github.com/saftman/streamkit/pull/229">#229</a> · <a href="https://github.com/saftman/streamkit/pull/117">#117</a> |
| <img src="https://avatars.githubusercontent.com/u/140731900?v=4" width="32" height="32" alt=""> <a href="https://github.com/zaiduuxd">@zaiduuxd</a> | 5 | 1<br><sub><a href="https://github.com/saftman/streamkit/issues/63">#63</a></sub> | <a href="https://github.com/saftman/streamkit/pull/153">#153</a> · <a href="https://github.com/saftman/streamkit/pull/124">#124</a> · <a href="https://github.com/saftman/streamkit/pull/119">#119</a> · <a href="https://github.com/saftman/streamkit/pull/114">#114</a> · <a href="https://github.com/saftman/streamkit/pull/100">#100</a> |
| <img src="https://avatars.githubusercontent.com/u/162955781?u=6cca8bd5497bc611c63c8eba874ac72f319e40c9&amp;v=4" width="32" height="32" alt=""> <a href="https://github.com/shi1720">@shi1720</a> | 1 | 1<br><sub><a href="https://github.com/saftman/streamkit/issues/136">#136</a></sub> | <a href="https://github.com/saftman/streamkit/pull/154">#154</a> |
| <img src="https://avatars.githubusercontent.com/in/29110?v=4" width="32" height="32" alt=""> <a href="https://github.com/apps/dependabot">dependabot[bot]</a> | 3 | 0 | <a href="https://github.com/saftman/streamkit/pull/13">#13</a> · <a href="https://github.com/saftman/streamkit/pull/14">#14</a> · <a href="https://github.com/saftman/streamkit/pull/12">#12</a> |
<!-- contributors:end -->

## License

MIT — see [LICENSE](LICENSE).

Keywords: obs, obs-websocket, streaming, irl, irl-streaming, rtmp, srt, srtla, twitch, overlay, brb, scene switch, bitrate, streaming tools, self-hosted, dashboard, python, good first issue, help wanted.
