# StreamKit roadmap

StreamKit is an offline streaming toolkit for IRL streamers, OBS users and content creators. This roadmap shows what works today and what is next. It is a direction, not a promise of dates.

The current public preview is [v0.3.0-alpha](https://github.com/saftman/streamkit/releases/tag/v0.3.0-alpha). Changes in [Unreleased](CHANGELOG.md#unreleased) are available on main only.

## First stable release

Track the [release checks](https://github.com/saftman/streamkit/milestone/9) separately from long-term features. Record the revision, platform, steps and outcome in each issue. Mark missing evidence as untested.

- [ ] Verify a clean install, first launch and shutdown on each advertised OS and architecture. Check asset names and checksums against the draft.
- [ ] Test upgrading a disposable alpha profile and restoring a backup. Confirm redaction in exported diagnostics.
- [ ] Verify the first-run flow on a narrow phone and desktop, including missing devices and keyboard navigation.
- [ ] Check read-only scene discovery in real OBS and measured bitrate with a real local relay. Record the tested versions. Keep unavailable controls disabled.
- [ ] Review dashboard host restrictions [#28](https://github.com/saftman/streamkit/issues/28), CI results, open regressions, signing status, release notes and rollback steps before promotion. Publishing is a separate maintainer decision.

## Available today

The alpha includes these features. Device and platform checks are tracked separately above.

| Area | What works | Where |
| --- | --- | --- |
| Ingest URLs | Parse `rtmp://`, `rtmps://`, `srt://` and `srtla://` URLs; validate host, port and SRT parameters | `streamkit parse`, `streamkit.ingest` |
| Secret masking | Mask stream keys, SRT `streamid`/`passphrase`, URL passwords and secret RTMP query parameters | `streamkit mask`, `streamkit.ingest` |
| Bitrate presets | Landscape presets from 720p30 to 2160p60 with audio and ceiling checks | `streamkit presets`, `streamkit.presets` |
| Portrait presets | Vertical 1080×1920 presets for phone-only streams | `streamkit presets --portrait`, `streamkit.presets` |
| obs-websocket helpers | Build Identify payloads (op 1) with authentication and connection URLs | `streamkit.obs` |
| BRB scene collection | Generate an OBS Scene Collection JSON with Live and BRB scenes | `streamkit brb`, `streamkit.obs` |
| Stream-drop watchdog | State machine plus CLI that reads heartbeat lines and outputs show/hide BRB actions | `streamkit watchdog`, `streamkit.watchdog` |
| Local dashboard | Guided setup, up to three ingest endpoints, measured local relay monitoring and an OBS connection test | `streamkit dashboard` |
| Packaging and releases | Standalone builds, portable archives, wheel/sdist, checksums and draft prereleases | GitHub Releases, release workflow |

## Experimental and limited

These parts work but have important limits. Do not treat them as finished production controls.

- **Dashboard** shows measured, estimated or unavailable values according to the connected sources. Live OBS scene switching and encoder control are still unavailable. Keep the server on loopback by default.

- **OBS text source:** the BRB scene uses the Windows source id `text_gdiplus_v2`; check the import in your OBS version and on other operating systems.
- **Watchdog:** reads heartbeat lines from stdin. Feeding it real heartbeats (for example from an ingest probe or OBS events) is left to the caller.
- **Binaries:** Windows executables are not code-signed yet. macOS builds are not notarized. SmartScreen or Gatekeeper warnings are expected.
- **Packaging:** StreamKit is not on PyPI yet; install from source or use the release downloads.

## Planned modules

The toolkit is growing into modular areas. Issues labelled `help wanted` and `good first issue` are open for contributors. Follow the linked issues for exact requirements and progress.

| Module | Status | Next steps | Issues |
| --- | --- | --- | --- |
| OBS Control | Planned | obs-websocket 5 client: connect, start/stop stream and recording, switch scenes, audio mixer controls, automatic reconnect | [#8](https://github.com/saftman/streamkit/issues/8) |
| Stream Monitoring | Partial | Remote relay monitoring and heartbeat silence detection | [#34](https://github.com/saftman/streamkit/issues/34) |
| Ingest | Partial | SRT edge cases and batch parsing | [#78](https://github.com/saftman/streamkit/issues/78), [#76](https://github.com/saftman/streamkit/issues/76) |
| Design system | Partial | Document tokens and audit contrast and focus | [#45](https://github.com/saftman/streamkit/issues/45), [#49](https://github.com/saftman/streamkit/issues/49) |
| Tool Library and onboarding | Partial | Catalog search and first-run review | [#47](https://github.com/saftman/streamkit/issues/47), [#127](https://github.com/saftman/streamkit/issues/127) |
| Creator Tools | Planned | Local session history and JSON export; stream markers, Twitch integration and session reports later | [#51](https://github.com/saftman/streamkit/issues/51) |
| Automation and IRL Streaming | Planned | Event-based actions, scheduled triggers, webhooks, low-bitrate scene switching and stream recovery | See [issues](https://github.com/saftman/streamkit/issues) |
| Audio Tools | Planned | OBS audio mixer and monitoring helpers after the OBS client exists | Depends on [#8](https://github.com/saftman/streamkit/issues/8) |
| Plugins and extensions | Planned | Local plugin manifest, discovery loader, example plugin and documented API | [#52](https://github.com/saftman/streamkit/issues/52) |
| Settings and Diagnostics | Planned | Safe `streamkit diagnose` report, dashboard preferences and troubleshooting guides | [#53](https://github.com/saftman/streamkit/issues/53), [#54](https://github.com/saftman/streamkit/issues/54) |
| Translations | Planned | Dashboard localization with English and German first | [#50](https://github.com/saftman/streamkit/issues/50) |
| Integrations and overlays | Planned | OBS overlay templates and Twitch API integration | [#7](https://github.com/saftman/streamkit/issues/7) |
| Security and packaging | Planned | Host header validation and security headers, Windows code signing, PyPI Trusted Publishing | [#28](https://github.com/saftman/streamkit/issues/28), [#29](https://github.com/saftman/streamkit/issues/29), [#30](https://github.com/saftman/streamkit/issues/30) |

## Release principles

- Features are marked available only when they are implemented, tested and documented.
- Simulated data is always labelled as local or simulated. Measured data and mock data are never mixed without a label.
- Releases are created as draft prereleases first. Standalone downloads include `SHA256SUMS.txt`.
- Breaking changes and known limitations are listed in the release notes under `docs/releases/`.

Want to help? Pick an issue labelled `good first issue` or `help wanted`, comment on it, and read [CONTRIBUTING.md](CONTRIBUTING.md).
