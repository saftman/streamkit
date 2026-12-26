# streamkit

<p align="center">
  <img src="https://raw.githubusercontent.com/saftman/streamkit/main/assets/streamkit-256.png" width="96" height="96" alt="StreamKit logo">
</p>

[![Latest release](https://img.shields.io/github/v/release/saftman/streamkit?include_prereleases&label=release)](https://github.com/saftman/streamkit/releases)
[![CI](https://github.com/saftman/streamkit/actions/workflows/ci.yml/badge.svg)](https://github.com/saftman/streamkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![Good first issues](https://img.shields.io/badge/contributions-good%20first%20issues-7057ff.svg)](https://github.com/saftman/streamkit/labels/good%20first%20issue)

Open-source helpers and a local web dashboard for IRL streaming and OBS workflows, written in pure Python (stdlib only, Python 3.9–3.13). Download a standalone executable for Windows, Linux or macOS, or install from source.

`streamkit` is an open-source toolkit for people who stream from a phone or backpack rig through RTMP, SRT or SRTLA ingest and switch scenes in OBS. It includes foundations for a self-hosted IRL setup: a MediaMTX relay config generator, real bitrate and metrics helpers, an automatic scene-switching engine and documented encoder compatibility. It needs no cloud service and no StreamKit account: every function runs locally or on infrastructure you control.

**Current status:** `v0.1.0-alpha` — first public preview. The CLI tools and library helpers are ready to use. The new setup wizard (`streamkit setup` and the dashboard Setup page) guides deployment, source, ingest, OBS connection testing, automation settings and verification. Live OBS scene switching and encoder control are still open. See [Known limitations](#known-limitations) and the [public roadmap](ROADMAP.md).

## Download

Get the latest prerelease from the [Releases page](https://github.com/saftman/streamkit/releases). No Python installation is needed for the standalone builds.

### Windows

1. Download `streamkit-v0.1.0-alpha-windows-x64-portable.zip` (recommended) or the standalone `streamkit-v0.1.0-alpha-windows-x64.exe` from the [v0.1.0-alpha release](https://github.com/saftman/streamkit/releases/tag/v0.1.0-alpha).
2. Extract the ZIP (or put the `.exe` in any folder).
3. Run it from a terminal:

   ```powershell
   .\streamkit.exe --version
   .\streamkit.exe dashboard
   ```

The executable is not code-signed, so Windows SmartScreen may warn you. Verify the file against `SHA256SUMS.txt` from the release assets before running it.

### Linux and macOS

Portable archives are built and smoke-tested by the release workflow on GitHub-hosted runners. Download the archive for your platform from the [latest release](https://github.com/saftman/streamkit/releases), for example `streamkit-v0.1.0-alpha-linux-x64-portable.tar.gz`:

```bash
tar -xzf streamkit-v0.1.0-alpha-linux-x64-portable.tar.gz
./streamkit --version
./streamkit dashboard
```

macOS binaries are not notarized by Apple. Allow the app in **System Settings → Privacy & Security** only after you verified the checksum.

### From source (Python 3.9+)

```bash
git clone --branch v0.1.0-alpha https://github.com/saftman/streamkit.git
cd streamkit
python -m pip install .
streamkit --version
```

StreamKit is not published on PyPI yet. While you work on the code, use `python -m pip install -e .` instead so changes apply without reinstalling. No runtime dependencies.

## Screenshots

Actual screenshots of the local dashboard, captured from `streamkit dashboard`:

![StreamKit dashboard](docs/screenshots/dashboard-desktop.png)

![StreamKit Stream Keys page](docs/screenshots/stream-keys-desktop.png)

<img src="docs/screenshots/dashboard-mobile.png" alt="StreamKit dashboard on a phone" width="260">

The buttons change local browser state only; OBS is not connected in this release.

## Features

- **First-run setup wizard** (`streamkit setup` and dashboard **Setup** page): six guided steps for deployment (local, home server, VPS, hybrid), source (smartphone, hardware encoder, OBS, custom SRT/RTMP), ingest settings with copyable masked endpoints, OBS WebSocket connection test and scene discovery, automation scenes/thresholds/recovery delay, and verification. Saves progress, shows clear errors and troubleshooting, validates configuration, stores secrets privately and masks them in the UI. Includes safe configuration export, redacted diagnostic reports and generated MediaMTX config download. See the [setup guides](docs/guides/first-stream.md).
- **OBS WebSocket 5 probe** (`streamkit.obs_probe`): real handshake, optional SHA-256 authentication and `GetSceneList` request with clear error codes for connection refused, timeout, authentication required/failed, TLS and protocol errors. Passwords are never returned in responses.
- **Web dashboard** (`streamkit dashboard`): a dark control panel with Stream start/stop, three Ingest rows (Mute/Unmute/Fix), Scene buttons, Ingest Preview, a 60-second bitrate chart, a Setup page, a Stream Keys page with Show/Copy, and status pills. Responsive for desktop and phone, with keyboard shortcuts (`1`–`5` scenes, `m` mute, `g`/`k` pages, `?` help, `Esc` close). Dashboard simulation state is stored in the browser (`localStorage`); setup settings are saved by the local backend.
- **Ingest URL parsing** for `rtmp://`, `rtmps://`, `srt://` and `srtla://` with default ports (1935, 443, 6000, 5000), SRT `mode`/`latency`/`streamid` support and clear `ValueError` messages.
- **Log-safe masking** of stream keys, URL passwords, SRT `streamid`/`passphrase` values and secret RTMP query parameters (`key`, `token`, etc.), so you can paste URLs into logs, issues or chat without leaking secrets.
- **Bitrate presets** from 720p30 to 2160p60 with audio included and ingest-ceiling warnings that keep 10% headroom.
- **Portrait presets** for phone-only streams: `streamkit presets 1920 30 --portrait` recommends `1080p30-portrait` (4500 kbps) or `1080p60-portrait` (6500 kbps).
- **obs-websocket 5 helpers**: build Identify payloads (op 1), including the SHA-256 + Base64 authentication string, and obs-websocket URLs.
- **BRB scene collection generator**: creates an OBS Scene Collection JSON with `Live` and `BRB` scenes (text + optional image source).
- **Stream-drop watchdog**: a small, tested state machine plus `streamkit watchdog` CLI that reads heartbeat lines from stdin and says when to show and hide the BRB scene.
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
| Windows 10/11 x64 | Yes: `.exe` and portable ZIP (built and tested for `v0.1.0-alpha`) | Yes (Python 3.9+) |
| Linux x64 | Yes: portable `.tar.gz` (built and smoke-tested by the release workflow) | Yes (Python 3.9+) |
| macOS | Yes: portable `.tar.gz` (built and smoke-tested by the release workflow; architecture depends on the runner) | Yes (Python 3.9+) |

Standalone binaries bundle Python 3.11 and need no separate Python installation. CI runs the unit tests on Ubuntu with Python 3.9–3.13; the release workflow runs the full test suite and smoke-tests every built binary without a Python environment.

## CLI examples

```bash
streamkit --version
streamkit dashboard --port 8765
streamkit parse "srt://gw.example.com:6000?streamid=publish/live&latency=150"
streamkit mask "rtmp://live.example.com/live/supersecretkey"
streamkit presets 1080 60 --max-kbps 7500
streamkit presets 1920 30 --portrait
streamkit brb --text "Be right back" --image C:/overlays/brb.png --out brb.json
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
```

`streamkit setup` runs the interactive wizard. `streamkit setup --answers answers.json` runs it non-interactively. `streamkit setup show --reveal` prints real ingest URLs; keep that output private. `streamkit setup` and the dashboard Setup page share `~/.streamkit/setup.json` (override with `--config` or `streamkit dashboard --setup-path`).

## Guides

- [First IRL stream](docs/guides/first-stream.md)
- [Windows home hosting](docs/guides/windows-home-hosting.md)
- [Linux VPS hosting](docs/guides/linux-vps-hosting.md)
- [Docker installation status](docs/guides/docker.md)
- [OBS configuration](docs/guides/obs-configuration.md)
- [Smartphone encoder setup](docs/guides/smartphone-encoder.md)
- [Troubleshooting connection problems](docs/guides/troubleshooting.md)

`streamkit parse` prints raw URL parts, including the stream key. Use `streamkit mask` before you share URLs publicly.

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
python scripts/release/release_meta.py v0.1.0-alpha
python -m pip install "pyinstaller==6.22.3"
python -m PyInstaller --clean --noconfirm --distpath dist --workpath build/pyinstaller scripts/release/streamkit.spec
python scripts/release/smoke_test.py dist/streamkit.exe
```

## Known limitations

- **The dashboard is a local control panel only.** Simulation buttons change local state in your browser. It does not control OBS scene switching or start a real encoder yet. The bitrate chart plots a local estimate of the configured ingests, not measured network traffic. The "OBS not connected" pill is not wired to live status yet, and the Ingest Preview is a local placeholder. The Setup page does test the OBS WebSocket connection and discover scenes, and saves the scene mapping for the reliability engine; sending live scene-switch commands is still separate work.
- **Setup depends on MediaMTX and OBS.** The wizard generates and verifies configuration, starts no relay process and installs nothing. Server availability is checked only for local deployments because the MediaMTX API listens on loopback on the relay host; remote deployments show that check as skipped. OBS connectivity was tested against a local obs-websocket 5 test server, not a live OBS instance in the onboarding work. Physical encoders, phones and a real VPS were not tested.
- **Digits vs. secrets in setup.** Stream keys and the OBS password are stored in the private setup file (`~/.streamkit/setup.json` by default, mode 0600 where supported). They are masked in API responses, safe exports and diagnostic reports. `mediamtx.yml` still contains stream key path names and must stay private. The dashboard Stream Keys page remains browser-only `localStorage` and is not sent to the server.
- **No QR setup generation and no Docker package yet.** Moblin (`moblin://` deep links) and Larix Broadcaster (Larix Grove) have app-side QR/deep-link import, but StreamKit does not generate QR codes. No official Docker image or Compose file is shipped; see [docs/guides/docker.md](docs/guides/docker.md).
- **Parsing and masking** are offline; no connection is opened.
- **BRB scene collection:** in `v0.1.0-alpha`, `streamkit brb` writes scene items outside `settings.items`, so OBS may import an empty BRB scene; the fix is open in PR #21. The text source uses the Windows OBS source id `text_gdiplus_v2`. Import it in OBS via **Scene Collection → Import** and check it in your OBS version.
- **Relay config is not a bundled media server.** StreamKit generates a config for MediaMTX, which you install and run separately. The generated config was validated with MediaMTX v1.23.0 and tested locally with FFmpeg 7.0.2 synthetic RTMP and SRT streams (including a passphrase-protected SRT path and forwarding to a second relay). It has **not** been tested with physical encoders, smartphones, bonded cellular networks or production traffic. Plain RTMP and SRT publisher ingest are generated; RTMPS ingest is not (it needs a TLS certificate), and MediaMTX does not terminate SRTLA directly.
- **SRTLA needs a gateway.** BELABOX always publishes through SRTLA to an SRTLA receiver, which then outputs plain SRT. Run a compatible SRTLA receiver and point its SRT output at the generated SRT ingest; StreamKit does not include an SRTLA server.
- **Scene switching is a library engine, not a live OBS controller.** `SceneSwitcher` and `ReliabilityEngine` map real measurements and connection events to OBS scenes and produce obs-websocket 5 requests, but the WebSocket transport and dashboard wiring are still open work. They never switch on fabricated, unavailable or estimated monitoring values; they switch only when you feed them real measurements.
- **Ingest source failover is not network bonding.** The reliability engine can switch between a primary and backup ingest source, but it does not combine multiple network paths into one bonded connection. True bonding needs a separate bonding solution; a single SRTLA path is also not bonding.
- **The dashboard alert API has no visible alert list yet.** The local server stores and acknowledges alerts through `GET /api/alerts` and `POST /api/alerts/ack` (with the `X-Streamkit-Action: alerts:write` header for changes), but the static dashboard pages do not render them yet. Dashboard frontend work is tracked separately. Alert delivery to external services is also not included; alert integrations are extension points for contributors.
- **The reliability engine is a library and backend module.** There is no `streamkit reliability` CLI command yet. It accepts real telemetry through adapters (`on_mediamtx`, `on_ffmpeg_progress`, `on_metrics`, `on_source_status`, `on_service_status`, `sample_resources`) and supplies OBS scene requests as payloads; a live OBS/WebSocket client still has to send them.
- **Server resource counters depend on the platform.** CPU and memory are measured from Linux `/proc` and Windows system APIs. Network throughput is measured on Linux only; on Windows it is reported as unavailable. SRT jitter is not exposed by MediaMTX and is reported as unavailable; RTMP telemetry has no packet loss, latency or jitter measurements.
- **Reliability tests use simulated events and synthetic streams.** Automated tests feed controlled timestamps and generated FFmpeg streams. Physical encoders, phones, bonded cellular networks and production traffic were not tested; the printed recovery times from the optional integration test are a single observed local run, not a benchmark.
- **Encoder profiles are documented compatibility, not certification.** Protocols were checked against official project documentation on 2026-12-25. Physical hardware and mobile apps were not tested here; verify your exact encoder model and version with the generated ingest URLs before relying on it.
- **Forward stream keys live in the generated YAML.** `streamkit relay` prints a redacted summary, but the MediaMTX config file itself can contain forward credentials. Keep it private and do not commit it.
- **Open alpha fixes:** port `:0` handling (#20), obs-websocket helper validation (#22), dashboard start error handling (#23) and Windows CI (#24) are open pull requests that are not part of `v0.1.0-alpha`.
- **No PyPI package, no auto-update, unsigned binaries.** The dashboard also has no Host-header validation or security headers; keep it on `127.0.0.1` (the default).
- Full list and workarounds: [v0.1.0-alpha release notes](docs/releases/v0.1.0-alpha.md#known-limitations).

## Roadmap

- Connect the dashboard to OBS through obs-websocket 5 (start/stop stream, switch scenes, show real stream health) — [#8](https://github.com/saftman/streamkit/issues/8).
- Feed the bitrate chart with measured ingest data instead of the local estimate — [#9](https://github.com/saftman/streamkit/issues/9).
- Overlay templates (BRB, offline, low-bitrate) with a generator command — [#7](https://github.com/saftman/streamkit/issues/7).
- Wire the relay config generator, bitrate monitor and scene engine into the dashboard, and add relay process management and SRTLA gateway support.
- More ingest helpers: ffmpeg/MediaMTX command builders, SRT passphrase handling, multi-ingest failover.
- Merge pending QA fixes, publish to PyPI, and add signed Windows builds.

## Contributing

Contributions are very welcome, also from first-time contributors!

**Start here:** [open good first issues](https://github.com/saftman/streamkit/labels/good%20first%20issue) &middot; [help wanted](https://github.com/saftman/streamkit/labels/help%20wanted) &middot; [roadmap](ROADMAP.md) &middot; [contributors](CONTRIBUTORS.md) &middot; [CHANGELOG](CHANGELOG.md) &middot; [release notes](docs/releases/v0.1.0-alpha.md)

- Issues labelled **`good first issue`** are small, self-contained and have clear acceptance criteria.
- Issues labelled **`help wanted`** are bigger features with maintainer feedback.
- Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, project layout and the few style rules.
- Comment on an issue before you start so nobody duplicates work. Open a pull request against `main` and link the issue with `Fixes #123`.
- Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately as described in [SECURITY.md](SECURITY.md).

No third-party runtime dependencies, no build step, no cloud account: a good place for a first open-source pull request.

## Contributors

Thank you to everyone who contributed to StreamKit. The full list is in [CONTRIBUTORS.md](CONTRIBUTORS.md); highlights:

- [@saftman](https://github.com/saftman) — maintainer: toolkit, dashboard, obs-websocket helpers, watchdog, CI, docs, security policy and release pipeline.
- [@moaedsamer](https://github.com/moaedsamer) — `streamkit watchdog` CLI (#10) and dashboard keyboard shortcuts with help dialog (#15).
- [@aaqilmohamedkt](https://github.com/aaqilmohamedkt) — portrait bitrate presets (#16), RTMP query-parameter masking (#19) and unit tests for the release tooling (#31).
- [@elmehdibajji45-lang](https://github.com/elmehdibajji45-lang) — CLI tests for `brb --out`, `brb --image` and error exit codes (#11).
- dependabot[bot] — automated GitHub Actions and setuptools dependency updates (#12, #13, #14).

## License

MIT — see [LICENSE](LICENSE).

Keywords: obs, obs-websocket, streaming, irl, irl-streaming, rtmp, srt, srtla, twitch, overlay, brb, scene switch, bitrate, streaming tools, self-hosted, dashboard, python, good first issue, help wanted.
