# Changelog

All notable changes to streamkit are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `streamkit.relay_config` and `streamkit relay`: generate a MediaMTX YAML config from a JSON spec for self-hosted RTMP/SRT IRL relays. Supports multiple publisher paths, SRT publish passphrases, RTMP/SRT/RTSP forwards, loopback-only API and Prometheus metrics, redacted summaries and private output files. Disables unused RTSP/HLS/WebRTC/MoQ/UI/playback listeners.
- `streamkit.bitrate`: real bitrate from monotonic byte counters (`BitrateMonitor`) and MediaMTX Prometheus metrics (`path_inbound_bytes`). Returns `None` instead of fabricated values and rejects stale or backwards samples.
- `streamkit.scene_engine`: configurable IRL scene-switching state machine with `starting_soon`, `live`, `low_bitrate`, `connection_lost`, `reconnecting`, `brb` and `stream_ended` states, thresholds, hysteresis, delays, manual overrides, history and obs-websocket 5 scene request payloads.
- `streamkit.encoders` and `streamkit encoders`: documented protocol compatibility profiles for OBS Studio, Moblin, Larix Broadcaster, BELABOX and generic RTMP/SRT encoders, separating documented protocols from direct relay ingest support.
- Optional `tests/test_irl_integration.py` real streaming test, run only when `STREAMKIT_MEDIAMTX_BIN` and `STREAMKIT_FFMPEG_BIN` are set.

### Compatibility notes

- Generated relay configs validate with MediaMTX v1.23.0 `--validate-conf`.
- Local testing with FFmpeg 7.0.2 generated test streams verified RTMP publish, passphrase-protected SRT publish, RTMP forward, SRT forward and bitrate measurement from MediaMTX metrics (about 1116 kbps RTMP and 865 kbps SRT in the recorded run). Paths went offline when the test encoders stopped.
- Compatibility verification used synthetic streams only; physical encoders, mobile apps, bonded cellular and production networks were not tested.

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

[Unreleased]: https://github.com/saftman/streamkit/compare/v0.1.0-alpha...HEAD
[0.1.0-alpha]: https://github.com/saftman/streamkit/releases/tag/v0.1.0-alpha
