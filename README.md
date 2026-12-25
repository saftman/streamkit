# streamkit

[![CI](https://github.com/saftman/streamkit/actions/workflows/ci.yml/badge.svg)](https://github.com/saftman/streamkit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](pyproject.toml)
[![Good first issues](https://img.shields.io/badge/contributions-good%20first%20issues-7057ff.svg)](https://github.com/saftman/streamkit/labels/good%20first%20issue)

Offline helpers and a local web dashboard for IRL streaming and OBS workflows, written in pure Python (stdlib only, Python 3.9+).

`streamkit` is an open-source toolkit for people who stream from a phone or backpack rig through RTMP, SRT or SRTLA ingest and switch scenes in OBS. It does not connect to any cloud service: every function is local, deterministic and easy to test.

## Features

- **Web dashboard** (`streamkit dashboard`): a dark control panel with Stream start/stop, three Ingest rows (Mute/Unmute/Fix), Scene buttons, Ingest Preview, a 60-second bitrate chart, a Stream Keys page with Show/Copy, and status pills. Responsive for desktop and phone, with keyboard shortcuts (`1`–`5` scenes, `m` mute, `g`/`k` pages, `?` help, `Esc` close). State is stored in the browser (`localStorage`); no account or cloud connection is needed.
- **Ingest URL parsing** for `rtmp://`, `rtmps://`, `srt://` and `srtla://` with default ports (1935, 443, 6000, 5000), SRT `mode`/`latency`/`streamid` support and clear `ValueError` messages.
- **Log-safe masking** of stream keys, SRT `streamid` and `passphrase` values, so you can paste URLs into logs, issues or chat without leaking secrets.
- **Bitrate presets** from 720p30 to 2160p60 with audio included and ingest-ceiling warnings that keep 10% headroom.
- **obs-websocket 5 helper**: builds Identify payloads (op 1), including the SHA-256 + Base64 authentication string.
- **BRB scene collection generator**: creates a minimal OBS Scene Collection JSON with `Live` and `BRB` scenes (text + optional image source).
- **Stream-drop watchdog**: a small, tested state machine that says when to show and hide the BRB scene based on ingest heartbeats.

## Install

Install from a clone of the repository (it is not published on PyPI):

```bash
git clone https://github.com/saftman/streamkit.git
cd streamkit
python -m pip install .
```

While you work on the code, use `python -m pip install -e .` instead so changes apply without reinstalling. No runtime dependencies.

## CLI examples

```bash
streamkit dashboard --port 8765
streamkit parse "srt://gw.example.com:6000?streamid=publish/live&latency=150"
streamkit mask "rtmp://live.example.com/live/supersecretkey"
streamkit presets 1080 60 --max-kbps 7500
streamkit brb --text "Be right back" --image C:/overlays/brb.png --out brb.json
```

## Library examples

```python
from streamkit.ingest import parse_ingest, mask_ingest
from streamkit.presets import recommend_preset, check_ceiling
from streamkit.obs import identify_payload, brb_scene_collection
from streamkit.watchdog import StreamWatchdog

ingest = parse_ingest("rtmp://live.example.com/live/key")
print(ingest.host, ingest.port, mask_ingest("rtmp://live.example.com/live/key"))

preset = recommend_preset(1080, 60)
print(preset.name, preset.total_kbps, check_ceiling(preset.total_kbps, 7500))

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

## Scope and honest limits

- The dashboard is a local control panel: buttons change local state in your browser. It does not control OBS or start a real encoder yet. The bitrate chart plots a local estimate of the configured ingests, not measured network traffic. The "OBS not connected" pill is always shown until an obs-websocket client is wired in.
- Stream keys are stored only in your browser's `localStorage` and are never sent to the server.
- Parsing and masking are offline; no connection is opened.
- The BRB scene collection is a minimal skeleton. Import it in OBS via **Scene Collection -> Import** and check it in your OBS version.
- The watchdog is a pure state machine. Feeding it real heartbeats (for example from obs-websocket events or an ingest probe) is left to the caller.

## Roadmap

- Connect the dashboard to OBS through obs-websocket 5 (start/stop stream, switch scenes, show real stream health).
- Feed the bitrate chart with measured ingest data instead of the local estimate.
- Vertical (portrait) bitrate presets for phone-only IRL streams.
- Overlay templates (BRB, offline, low-bitrate) with a generator command.
- More ingest helpers: ffmpeg/MediaMTX command builders, SRT passphrase handling, multi-ingest failover.

## Contributing

Contributions are very welcome, also from first-time contributors!

**Start here:** [open good first issues](https://github.com/saftman/streamkit/labels/good%20first%20issue) &middot; [help wanted](https://github.com/saftman/streamkit/labels/help%20wanted)

- Issues labelled **`good first issue`** are small, self-contained and have clear acceptance criteria.
- Issues labelled **`help wanted`** are bigger features with maintainer feedback.
- Read [CONTRIBUTING.md](CONTRIBUTING.md) for setup, project layout and the few style rules.
- Comment on an issue before you start so nobody duplicates work. Open a pull request against `main` and link the issue with `Fixes #123`.
- Please follow the [Code of Conduct](CODE_OF_CONDUCT.md). Report security problems privately as described in [SECURITY.md](SECURITY.md).

No third-party runtime dependencies, no build step, no cloud account: a good place for a first open-source pull request.

Keywords: obs, obs-websocket, streaming, irl, irl-streaming, rtmp, srt, srtla, twitch, overlay, brb, scene switch, bitrate, streaming tools, self-hosted, dashboard, python, good first issue, help wanted.
