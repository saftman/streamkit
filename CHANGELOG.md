# Changelog

All notable changes to streamkit are listed here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `SECURITY.md` with private vulnerability reporting, a Dependabot config for GitHub Actions and pip, and project URLs and classifiers in `pyproject.toml`.
- `.github/CODEOWNERS` and an `Auto request review` workflow that requests a review from `saftman` when a pull request from another person opens or reopens.
- Branch protection on `main`: required CI checks must pass, and force pushes and branch deletion are blocked.

### Fixed

- `StreamWatchdog` rejects non-finite (`nan`, `inf`) delays and timestamps with `ValueError`, so `streamkit watchdog --drop-after nan` exits with code 2 instead of running a watchdog that never triggers.
- Built packages (wheel) now include `streamkit/web/*`, so `streamkit dashboard` works after a normal `pip install .`.
- `POST /api/shutdown` requires the `X-Streamkit-Action: shutdown` header, so another website cannot stop the local server with a cross-origin request.
- README: corrected the `StreamWatchdog` example (one `update` call cannot return `show_brb`), added install-from-clone steps and direct links to good first issues.

## [0.1.0] - 2026-12-25

### Added

- Ingest URL parser for RTMP, RTMPS, SRT and SRTLA, with default ports and SRT `mode`/`latency`/`streamid` params.
- Log-safe masking of stream keys, SRT `streamid`/`passphrase` values and URL credentials.
- Bitrate presets (720p30 to 2160p60) with ingest ceiling warnings and 10% headroom.
- obs-websocket 5 Identify payload helper including the authentication string.
- BRB scene collection generator for OBS.
- `StreamWatchdog` state machine for stream drops and recovery.
- Local web dashboard (`streamkit dashboard`) with Stream, Ingests, Scene, Ingest Preview, Ingest Bitrate and Stream Keys pages. Responsive for desktop and mobile.
- GitHub setup: CI workflow, issue and pull request templates, contribution guide and code of conduct.

### Fixed

- `mask_ingest` now hides credentials in `user:password@host` URLs; before, they appeared in masked output.
