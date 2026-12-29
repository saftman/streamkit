# Changelog

All notable changes to streamkit are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- IRL Pro setup for local OBS with a restricted relay profile, offline SRT QR and separate local playback URL. Shareable diagnostics and setup exports redact hosts, paths and scene names.

- The Connect dashboard shows five connection modes and lets you copy an encoder URL without displaying the stream key. Checking your public IP requires a separate click.

- The browser demo includes session history. Packaging tests exercise installed distributions, and the relay integration matrix now covers FFmpeg over RTMP and SRT.
- The watchdog detects stalled heartbeats.

- StreamKit Connect (`streamkit.connect`, `streamkit connect`, `GET /api/connect`): detects local IPv4/IPv6 addresses, optional public IP and CGNAT hints, installed tools and local port availability; evaluates local, LAN, direct, VPN and self-hosted relay modes with honest status and next steps; generates masked SRT/RTMP encoder URLs and rejects loopback hosts for remote modes. Public IP lookup is opt-in; no router, firewall or VPN settings are changed.
- Managed MediaMTX (`streamkit.mediamtx_manager`, `streamkit manage install|configure|start|stop|status`): downloads the official release, verifies the pinned SHA-256 checksum or the release `checksums.sha256`, extracts only the executable, writes the relay YAML from saved setup and starts/stops the process with a private PID file. Foreign PIDs are never stopped.
- Guide `docs/guides/streamkit-connect.md` and the issue backlog for the StreamKit Remote Streaming milestone in `docs/planning/streamkit-remote-streaming.md`.

### Security

- The dashboard sends `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options` and `Referrer-Policy` headers on every response, and no API response is cached (#28).

### Changed

- OBS connection warnings appear as bottom-centered text on a transparent background.

### Fixed

- Desktop launcher no longer binds or opens a dashboard port owned by another application (for example OSSForge on 8765): ports are checked exclusively (SO_EXCLUSIVEADDRUSE on Windows), `allow_reuse_address` is disabled on Windows, and the browser opens only after `GET /api/health` returns the matching `service` and per-process `instance_id`. `/api/health` now includes `service` and `instance_id`.

## [1.0.0] - 2026-12-28

First stable release (git tag `v1.0.0`, package version `1.0.0`). See [docs/releases/v1.0.0.md](docs/releases/v1.0.0.md) for download instructions, verified checks and known limitations.

### Added

- Offline `streamkit diagnose` command for checking installed modules and dashboard assets before setup (#53).
- Preview and download standalone OBS Browser Source overlays from the dashboard or CLI (`streamkit overlay`) for BRB, offline and low-bitrate messages (#7).
- Live OBS Browser Source connection warnings from local MediaMTX measurements, with opt-in read-only `STREAMKIT_OVERLAY_TOKEN` access for authenticated dashboards (#168, #195).
- `streamkit parse --mask` JSON output with a masked target and redacted validation errors (#37).
- Square 1080 × 1080 presets, additional landscape presets and `headroom_percent` validation (#74).
- `streamkit brb --text-source` for choosing an alternate OBS text source ID (#162).
- Static GitHub Pages project site and an interactive browser demo that uses the real dashboard interface with synthetic data (#143, #213).
- Read-only MediaMTX monitoring through an opt-in local SSH tunnel and a CLI for inspecting MediaMTX v3 paths and connections (#217, #223).
- Read-only dashboard History backed by the local SQLite store (#219).
- Optional portable OBS setup on Windows, an offline Twitch IRC parser, and JSON Lines batch input for `parse` and `mask` (#221, #225, #227).
- Offline guides for the CLI reference, accessibility, FAQ, support, troubleshooting, OBS import verification, review and contributor onboarding.

### Changed

- Adopt the Handoff logo and publish the brand kit and original designs by @umarcodes (#174, #229, #231).
- Dashboard first-run setup stays usable at phone widths, and the Alerts page uses the shared empty-state design kit (#190, #194).
- Release workflow validates the exact artifact manifest before writing checksums (#150).
- Claim reminders and inactive claim release are automated, and contributor/review triage paths are documented (#146, #199).

### Fixed

- Restrict dashboard HTTP request hosts. Custom proxy hosts can be allowed explicitly with `--allowed-host` (#28).
- BRB scene collection input rejects blank, duplicate and colliding scene and source names (#157, #165).
- Setup API validates `deployment` and `source` types before checking allowed values (#204, #207).
- Server registry API validates payload field types and corrupt stores, returns JSON errors and saves atomically (#205, #209).
- Relay bitrate sampling resets when a monitored path disappears (#176, #178).
- Dashboard connection-token dialog and first-run navigation fixes (#182, #186).
- Restored Python 3.9 source installation and verified packaged web assets in Linux CI.
- Excluded automatic contributor table refreshes from contributor totals.

## [0.3.0-alpha] - 2026-12-26

### Added

- Dashboard ingest settings: configure up to three ingest endpoint names and URLs in Settings. URLs are validated with the existing ingest parser, persisted in dashboard preferences with migration from older state, and exposed only as masked URLs in state snapshots. The Ingests page now lists configured and unconfigured endpoints, marks missing URLs as **Not configured**, links to Settings and disables the local Mute/Fix simulation controls for unconfigured rows (#104).
- Automatic contributor tables in `README.md` and `CONTRIBUTORS.md`: `scripts/update_contributors.py` aggregates merged pull requests and linked closing issues, renders avatars, profile links, merged PR counts, unique issues patched and recent PRs, and lists automation accounts at the end (#105, #106, #109, #110).
- Free, least-privilege GitHub maintenance workflows using only `GITHUB_TOKEN`: Issue Assistant, PR Manager, CI Failure Assistant and Nightly Maintenance (#93). There is no paid AI service and no automatic merging of external contributions.
- `Update Contributors` automation: nightly and on pushes to `main`, it opens a pull request for changed tables, approves the held `pull_request` CI run for the bot branch, waits for required checks and squash-merges (#108).
- Original vector assets in `docs/assets/`: a 1600 × 640 release banner and a 1400 × 620 architecture diagram, each with a PNG export and usage note.
- Refreshed dashboard screenshots for Overview, Live Control, OBS Control, First-run setup, Stream Sources, Settings and the mobile control dock, captured from the current dashboard with synthetic local relay and OBS test services.
- README improvements for new visitors and contributors: a short "Why StreamKit" overview, the architecture diagram, current screenshots, dynamic stars and contributors badges, release and contribution links, and a list of reserved good first issues.

### Changed

- Dashboard and docs version updated to `v0.3.0-alpha` (`0.3.0a0`), with release notes in `docs/releases/v0.3.0-alpha.md`.
- Release download tables in README and `docs/desktop.md` updated to the `v0.3.0-alpha` asset names.
- Release notes for the current release are linked from the README instead of the `v0.1.0-alpha` notes, and the obsolete open-alpha-fix limitation was removed.

### Fixed

- Contributor table updates no longer leave bot-created pull requests blocked: the workflow finds the `pull_request` CI run, approves it when GitHub holds it as `action_required`, waits for success and then merges (#108).

## [0.2.0-alpha] - 2026-12-26

### Added

- No-CLI desktop launcher (`streamkit.desktop` and `streamkit-desktop` console script): starts the local dashboard on `127.0.0.1:8765` with automatic fallback to the next free port, opens the default browser, handles startup errors in `~/.streamkit/desktop.log` and a Windows message box, and stops cleanly on shutdown or `Ctrl+C`. Optional `--port` and `--no-browser` flags exist for development and smoke tests.
- Separate desktop release assets built with PyInstaller for every platform: `-windows-<arch>-desktop.zip` (windowed `StreamKit.exe`, no console window), `-linux-<arch>-desktop.tar.gz` (`StreamKit`, `StreamKit.desktop`, icon), and `-macos-<arch>-desktop.zip` (`StreamKit.app` bundle with `.icns` icon). Existing CLI executables and portable archives remain separate assets.
- `scripts/release/desktop_launcher.py`, `scripts/release/streamkit_desktop.spec` and `scripts/release/make_desktop_archive.py`, with desktop quick-start guides (`docs/desktop.md`, `docs/DESKTOP_GUIDE.md`), desktop smoke tests in `scripts/release/smoke_test.py --desktop`, and tests in `tests/test_desktop.py` and `tests/test_release_scripts.py`.
- Release `v0.2.0-alpha` (`0.2.0a0`) with updated release notes and README download sections for separate desktop and CLI versions.
- Premium dashboard design system and rebuilt web interface: neutral charcoal dark theme with shared spacing, border, radius, shadow, typography and status tokens; original stroke SVG icons; reusable cards, buttons, badges, tables, forms, banners and empty/error/loading states. Covers Overview, Live Control, Ingest Servers, OBS Control, Scene Automation, Network Monitoring, Stream Sources, Alerts, Recordings, Plugins, Deployment, Diagnostics, Settings and First-run setup. All pages read real backend state and label unconnected features honestly.
- Dedicated mobile control experience at phone widths: bottom dock with stream health, bitrate, uptime, current OBS scene, BRB / Live / Auto confirmed controls and a controls sheet with automation toggle, alerts, reconnect, disabled OBS scene list (with explanation) and page navigation; 44px+ touch targets and confirmation before disabling automation.
- Authoritative state synchronization (`streamkit.state`): `DashboardState` with snapshots, revision-ordered SSE events, heartbeat events, bounded event/activity history, subscriber fan-out, `Last-Event-ID`/`since` replay and fresh-snapshot recovery after gaps. New endpoints: `GET /api/state`, `GET /api/events` (SSE) and `POST /api/state/command` (`X-Streamkit-Action: state:write`). Commands check `expected_revision`, return HTTP 409 with the latest state on conflict, support idempotent `command_id`, and are never shown as successful before server confirmation.
- Persistent synced preferences: automation enabled/manual override (`live`, `brb`, or none) and stream target are stored in a private atomic local state file (`~/.streamkit/dashboard-state.json` by default, `--state-path` override) and validated on load. Setup saves, OBS probes, alert acknowledgements and server registry changes update the synced state.
- Background local MediaMTX monitoring in the dashboard server: polls `/v3/paths/list`, masks path names, derives real incoming/outgoing bitrate from byte-counter deltas between samples, reports readiness, quality (stable/low/measuring/offline) against the configured low-bitrate threshold, uptime, active ingest protocol and active source. Remote or unreachable relays report monitoring as unavailable with a reason; no values are estimated.
- Synced OBS probe state with freshness/stale indicators and discovered scene list. Live scene switching remains explicitly not connected (`control_supported: false`) and scene buttons are disabled.
- Remote dashboard protection: `STREAMKIT_DASHBOARD_TOKEN` (minimum 16 characters) is required for non-loopback binding; API and SSE endpoints accept `Authorization: Bearer` or `X-Streamkit-Token`; static assets remain available for the sign-in prompt. Optional HTTPS via `--tls-cert` and `--tls-key`, TLS pairing validation, warning for non-loopback without TLS, and `streamkit dashboard` CLI forwarding for the new server flags. Static assets send `Cache-Control: no-cache` so updated UI files revalidate.
- Tests for state snapshots, monitoring calculations (fake MediaMTX API with byte counters), OBS stale handling, command validation, persistence/corrupt state rejection, SSE broadcast/replay/heartbeat/reconnect, conflict and idempotency handling, auth, existing-endpoint hooks, CLI safety validation and static cache headers (`tests/test_state.py`, `tests/test_state_api.py`).
- First-run setup wizard (`streamkit setup` and dashboard **Setup** page): six steps for deployment, streaming source, ingest, OBS, automation and verification. Includes progress tracking, editable settings, copyable ingest endpoints with masked keys, secure password entry, configuration validation, safe export and redacted diagnostic report export. Only supported deployment, source and protocol options are offered.
- `streamkit.setup`: setup config model with validation, a private atomic JSON store (`~/.streamkit/setup.json` by default, mode 0600 where supported), masked endpoints, MediaMTX relay and reliability config derivation, real connectivity verification with troubleshooting hints, test stream instructions and secret-free diagnostic reports. Verification never includes raw MediaMTX path names.
- `streamkit.obs_probe`: stdlib obs-websocket 5 probe with handshake validation, optional SHA-256 authentication, `GetSceneList` scene discovery, friendly error codes and masked client frames.
- Setup API endpoints on the local dashboard: `GET /api/setup`, `POST /api/setup`, `POST /api/setup/verify`, `POST /api/setup/obs/test`, `POST /api/setup/reveal`, `POST /api/setup/relay`, `GET /api/setup/export` and `GET /api/setup/diagnostic`. Write actions require the `X-Streamkit-Action: setup:write` header; reveal actions are explicit POST requests and never expose secrets in regular GET responses.
- CLI setup commands: `streamkit setup [init]`, `show`, `verify`, `diagnose`, `export` and `relay`, plus `streamkit dashboard --setup-path`.
- Onboarding guides in `docs/guides/`: first IRL stream, Windows home hosting, Linux VPS hosting, Docker status, OBS configuration, smartphone encoder setup and connectivity troubleshooting. Includes an evaluation of Moblin `moblin://` deep links and Larix Grove QR import; StreamKit does not generate QR codes yet.
- Tests for setup configuration, secret redaction, verification success/failure/skipped paths using local fake TCP, HTTP, OBS WebSocket and relay API services, setup API auth and error handling, and setup CLI commands and interactive wizard.
- `streamkit.relay_config` and `streamkit relay`: generate a MediaMTX YAML config from a JSON spec for self-hosted RTMP/SRT IRL relays. Supports multiple publisher paths, SRT publish passphrases, RTMP/SRT/RTSP forwards, loopback-only API and Prometheus metrics, redacted summaries and private output files. Disables unused RTSP/HLS/WebRTC/MoQ/UI/playback listeners.
- `streamkit.bitrate`: real bitrate from monotonic byte counters (`BitrateMonitor`) and MediaMTX Prometheus metrics (`path_inbound_bytes`). Returns `None` instead of fabricated values and rejects stale or backwards samples.
- `streamkit.scene_engine`: configurable IRL scene-switching state machine with `starting_soon`, `live`, `low_bitrate`, `connection_lost`, `reconnecting`, `brb` and `stream_ended` states, thresholds, hysteresis, delays, manual overrides, history and obs-websocket 5 scene request payloads.
- `streamkit.encoders` and `streamkit encoders`: documented protocol compatibility profiles for OBS Studio, Moblin, Larix Broadcaster, BELABOX and generic RTMP/SRT encoders, separating documented protocols from direct relay ingest support.
- `streamkit.metrics`: truthful monitoring values labelled `measured`, `estimated` or `unavailable` with source and reason, plus real parsers for MediaMTX metrics, path and connection APIs, FFmpeg `-progress` output and local OS CPU, memory and network counters. Covers incoming/outgoing bitrate, stream availability, frame rate, packet loss, latency, jitter, dropped frames, connection duration, reconnection count, server CPU, memory and network throughput. Missing, stale or unsupported values stay unavailable.
- `streamkit.reliability`: connection state machine with watchdog timeout, configurable failure thresholds and delays, ingest source failover and failback (source switching, not network bonding), scene fallback and backup-video plan, OBS and service availability handling, service restart policies with backoff and give-up, duplicate alert prevention, manual scene/source override, scene dwell protection against rapid OBS switching, and safe state export/restore after an application restart.
- `streamkit.alerts`: alert engine with stream disconnected, low bitrate, reconnected, high resource usage and service unavailable alerts, per-type cooldowns, duplicate suppression, channel error isolation, in-memory/callback/dashboard channels and an atomic local `AlertStore`. External notification integrations remain open for contributors.
- Local dashboard alert API: `GET /api/alerts` lists stored dashboard alerts and unread counts; `POST /api/alerts/ack` acknowledges one alert or all alerts and requires the `X-Streamkit-Action: alerts:write` header. The server accepts `--alert-path` to choose the local alert store file.
- Automated tests for metrics, alerts, the alert API and reliability simulations (sudden interruption, unstable bitrate, repeated reconnects, OBS unavailable, media server/service unavailable, application restart, invalid configuration, simultaneous failures and rapid scene switching), plus optional `tests/test_reliability_integration.py` real MediaMTX/FFmpeg failover test.
- Optional `tests/test_irl_integration.py` real streaming test, run only when `STREAMKIT_MEDIAMTX_BIN` and `STREAMKIT_FFMPEG_BIN` are set.

### Compatibility notes

- Generated relay configs validate with MediaMTX v1.23.0 `--validate-conf`.
- Local testing with FFmpeg 7.0.2 generated test streams verified RTMP publish, passphrase-protected SRT publish, RTMP forward, SRT forward and bitrate measurement from MediaMTX metrics (about 1116 kbps RTMP and 865 kbps SRT in the recorded run). Paths went offline when the test encoders stopped.
- Compatibility verification used synthetic streams only; physical encoders, mobile apps, bonded cellular and production networks were not tested.
- A recorded local reliability integration run with MediaMTX v1.23.0 and FFmpeg 7.0.2 synthetic RTMP/SRT streams measured disconnect detection after about 1.1 s, failover after about 2.2 s and failback about 3.8 s after the primary encoder restarted. This is one observation of configured local recovery behavior, not a benchmark or a guarantee.
- Dashboard pages now render stored alerts, OBS probe results, synced automation preferences and measured local MediaMTX monitoring. Live OBS scene switching is still not wired to a persistent OBS client; scene buttons are disabled and automation overrides only persist and synchronize state. Recordings and plugins report unavailable/planned status. Visual checks used synthetic local MediaMTX/OBS test services in headless Chrome, not a physical encoder, phone, live OBS instance or VPS.
- Desktop builds are unsigned. Windows SmartScreen may warn about `StreamKit.exe`, and macOS may block the unsigned `StreamKit.app`. Linux file managers may require **Allow launching** for `StreamKit.desktop`. The desktop launcher always binds to `127.0.0.1` without authentication; use the CLI version for remote access, custom TLS or non-loopback binding. Desktop builds were smoke-tested on CI runners, not on physical desktops with every window manager.
- Docker packaging is not included and was not tested; the onboarding work ran on a computer without Docker. QR code generation for Moblin or Larix is evaluated but not implemented.

## [0.1.0-alpha] - 2026-12-25

First public prerelease (git tag `v0.1.0-alpha`). See [docs/releases/v0.1.0-alpha.md](docs/releases/v0.1.0-alpha.md) for the full release notes, limitations and installation instructions.

### Added

- Ingest URL parser for RTMP, RTMPS, SRT and SRTLA, with default ports and SRT `mode`/`latency`/`streamid` params.
- Log-safe masking of stream keys, URL credentials, SRT `streamid`/`passphrase` values and secret RTMP query parameters (`key`, `token`, etc.).
- Bitrate presets (720p30 to 2160p60) with ingest ceiling warnings and 10% headroom.
- Vertical (portrait) presets `1080p30-portrait` and `1080p60-portrait` via `recommend_portrait_preset()` and `streamkit presets --portrait` (#16).
- obs-websocket 5 helper: builds Identify payloads (op 1), including the SHA-256 + Base64 authentication string.
- BRB scene collection generator for OBS (`streamkit brb`).
- `StreamWatchdog` state machine and `streamkit watchdog` CLI subcommand (#10).
- Local web dashboard (`streamkit dashboard`): Stream, Ingests, Scene, Ingest Preview, Ingest Bitrate and Stream Keys pages, responsive for desktop and mobile, with keyboard shortcuts and a help dialog (#15).
- Standalone Windows executable and portable ZIP built with PyInstaller, plus Linux and macOS binaries built by the release workflow.
- Automated release workflow (`.github/workflows/release.yml`): verifies the tag against `main`, runs all tests, builds source distributions and binaries for Windows, Linux and macOS, smoke-tests each binary without a Python environment, generates `SHA256SUMS.txt` and creates or updates a **draft** GitHub prerelease. Published releases are never modified.
- Single-source version from `streamkit.__version__` (`0.1.0a0` for tag `v0.1.0-alpha`) and `scripts/release/release_meta.py` to map release tags to PEP 440 versions.
- Release screenshots in `docs/screenshots/` for the README and release notes (#2).
- `SECURITY.md` with private vulnerability reporting, a Dependabot config for GitHub Actions and pip, and project URLs and classifiers in `pyproject.toml`.
- `.github/CODEOWNERS` and an `Auto request review` workflow that requests a review from `saftman` when a pull request from another person opens or reopens.
- Branch protection on `main`: required CI checks must pass, and force pushes and branch deletion are blocked.
- GitHub setup: CI workflow, issue and pull request templates, contribution guide and code of conduct.

### Fixed

- `mask_ingest` now masks query parameters (`streamid`, `passphrase`, `key`, `token`) for RTMP(S) URLs, not only for SRT/SRTLA (#19).
- `StreamWatchdog` rejects non-finite (`nan`, `inf`) delays and timestamps with `ValueError`, so `streamkit watchdog --drop-after nan` exits with code 2 instead of running a watchdog that never triggers.
- Built packages (wheel and sdist) include `streamkit/web/*`, so `streamkit dashboard` works after a normal `pip install .`.
- `POST /api/shutdown` requires the `X-Streamkit-Action: shutdown` header, so another website cannot stop the local server with a cross-origin request.
- `mask_ingest` hides credentials in `user:password@host` URLs; before, they appeared in masked output.
- README: corrected the `StreamWatchdog` example (one `update` call cannot return `show_brb`), added install-from-clone steps and direct links to good first issues.

### Known limitations

See [docs/releases/v0.1.0-alpha.md](docs/releases/v0.1.0-alpha.md#known-limitations): the dashboard does not control OBS yet, and the fixes for the BRB scene JSON layout, ingest port 0, dashboard start errors and obs-websocket helper validation are open pull requests (#20–#23) that are not merged in this prerelease.

[Unreleased]: https://github.com/saftman/streamkit/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/saftman/streamkit/releases/tag/v1.0.0
[0.3.0-alpha]: https://github.com/saftman/streamkit/releases/tag/v0.3.0-alpha
[0.2.0-alpha]: https://github.com/saftman/streamkit/releases/tag/v0.2.0-alpha
[0.1.0-alpha]: https://github.com/saftman/streamkit/releases/tag/v0.1.0-alpha
