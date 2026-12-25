# streamkit

<p align="center">
  <img src="https://raw.githubusercontent.com/saftman/streamkit/main/assets/streamkit-256.png" width="96" height="96" alt="StreamKit logo">
</p>

[![Latest release](https://img.shields.io/github/v/release/saftman/streamkit?include_prereleases&label=release)](https://github.com/saftman/streamkit/releases)
[![CI](https://github.com/saftman/streamkit/actions/workflows/ci.yml/badge.svg)](https://github.com/saftman/streamkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![Good first issues](https://img.shields.io/badge/contributions-good%20first%20issues-7057ff.svg)](https://github.com/saftman/streamkit/labels/good%20first%20issue)

Offline helpers and a local web dashboard for IRL streaming and OBS workflows, written in pure Python (stdlib only, Python 3.9–3.13). Download a standalone executable for Windows, Linux or macOS, or install from source.

`streamkit` is an open-source toolkit for people who stream from a phone or backpack rig through RTMP, SRT or SRTLA ingest and switch scenes in OBS. It does not connect to any cloud service: every function is local, deterministic and easy to test.

**Current status:** `v0.1.0-alpha` — first public preview. The CLI tools and library helpers are ready to use. The dashboard is a local control-panel prototype and does **not** control OBS or an encoder yet. See [Known limitations](#known-limitations) and the [public roadmap](ROADMAP.md).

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

- **Web dashboard** (`streamkit dashboard`): a dark control panel with Stream start/stop, three Ingest rows (Mute/Unmute/Fix), Scene buttons, Ingest Preview, a 60-second bitrate chart, a Stream Keys page with Show/Copy, and status pills. Responsive for desktop and phone, with keyboard shortcuts (`1`–`5` scenes, `m` mute, `g`/`k` pages, `?` help, `Esc` close). State is stored in the browser (`localStorage`); no account or cloud connection is needed.
- **Ingest URL parsing** for `rtmp://`, `rtmps://`, `srt://` and `srtla://` with default ports (1935, 443, 6000, 5000), SRT `mode`/`latency`/`streamid` support and clear `ValueError` messages.
- **Log-safe masking** of stream keys, URL passwords, SRT `streamid`/`passphrase` values and secret RTMP query parameters (`key`, `token`, etc.), so you can paste URLs into logs, issues or chat without leaking secrets.
- **Bitrate presets** from 720p30 to 2160p60 with audio included and ingest-ceiling warnings that keep 10% headroom.
- **Portrait presets** for phone-only streams: `streamkit presets 1920 30 --portrait` recommends `1080p30-portrait` (4500 kbps) or `1080p60-portrait` (6500 kbps).
- **obs-websocket 5 helpers**: build Identify payloads (op 1), including the SHA-256 + Base64 authentication string, and obs-websocket URLs.
- **BRB scene collection generator**: creates an OBS Scene Collection JSON with `Live` and `BRB` scenes (text + optional image source).
- **Stream-drop watchdog**: a small, tested state machine plus `streamkit watchdog` CLI that reads heartbeat lines from stdin and says when to show and hide the BRB scene.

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
```

`streamkit parse` prints raw URL parts, including the stream key. Use `streamkit mask` before you share URLs publicly.

## Library examples

```python
from streamkit.ingest import parse_ingest, mask_ingest
from streamkit.presets import recommend_preset, recommend_portrait_preset, check_ceiling
from streamkit.obs import identify_payload, brb_scene_collection
from streamkit.watchdog import StreamWatchdog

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
```

## Tests

```bash
python -m unittest discover -s tests -v
```

Release tooling can be tested with a Python 3.11 environment:

```bash
python scripts/release/release_meta.py v0.1.0-alpha
python -m pip install "pyinstaller==6.22.3"
python -m PyInstaller --clean --noconfirm --distpath dist --workpath build/pyinstaller scripts/release/streamkit.spec
python scripts/release/smoke_test.py dist/streamkit.exe
```

## Known limitations

- **The dashboard is a local control panel only.** Buttons change local state in your browser. It does not control OBS or start a real encoder yet. The bitrate chart plots a local estimate of the configured ingests, not measured network traffic. The "OBS not connected" pill is always shown until an obs-websocket client is wired in, and the Ingest Preview is a local placeholder.
- **Stream keys** are stored only in your browser's `localStorage` and are never sent to the server.
- **Parsing and masking** are offline; no connection is opened.
- **BRB scene collection:** in `v0.1.0-alpha`, `streamkit brb` writes scene items outside `settings.items`, so OBS may import an empty BRB scene; the fix is open in PR #21. The text source uses the Windows OBS source id `text_gdiplus_v2`. Import it in OBS via **Scene Collection → Import** and check it in your OBS version.
- **The watchdog** is a pure state machine. Feeding it real heartbeats (for example from obs-websocket events or an ingest probe) is left to the caller.
- **Open alpha fixes:** port `:0` handling (#20), obs-websocket helper validation (#22), dashboard start error handling (#23) and Windows CI (#24) are open pull requests that are not part of `v0.1.0-alpha`.
- **No PyPI package, no auto-update, unsigned binaries.** The dashboard also has no Host-header validation or security headers; keep it on `127.0.0.1` (the default).
- Full list and workarounds: [v0.1.0-alpha release notes](docs/releases/v0.1.0-alpha.md#known-limitations).

## Roadmap

- Connect the dashboard to OBS through obs-websocket 5 (start/stop stream, switch scenes, show real stream health) — [#8](https://github.com/saftman/streamkit/issues/8).
- Feed the bitrate chart with measured ingest data instead of the local estimate — [#9](https://github.com/saftman/streamkit/issues/9).
- Overlay templates (BRB, offline, low-bitrate) with a generator command — [#7](https://github.com/saftman/streamkit/issues/7).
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
