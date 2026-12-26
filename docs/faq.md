# Frequently asked questions

## Does Streamkit need an internet connection?

The helpers and local dashboard are designed for offline use. Network access is only needed for the streaming services, ingest endpoints or OBS connections you choose to configure.

## Which ingest protocols are covered?

The project includes helpers for RTMP, SRT and SRTLA ingest parsing, along with bitrate presets for common IRL streaming setups. Check the guides in `docs/guides/` for protocol specific notes.

## Does Streamkit replace OBS?

No. Streamkit sits beside OBS. It can prepare BRB scene collections, talk to obs-websocket 5 and watch for stream drops, while OBS still handles scenes, sources and output.

## How are stream keys and passwords handled?

Treat ingest URLs, stream keys and obs-websocket passwords as secrets. Use the secret masking helpers before sharing screenshots or logs, and never commit a real key to a repository or scene collection.

## What should I include in a bug report?

Include the Streamkit version or commit, Python version, operating system, OBS and obs-websocket versions, the protocol involved and a sanitised example. Say whether the problem happens in the dashboard, a helper command or the watchdog.

## Where should security problems go?

Follow SECURITY.md. Do not post a working stream key, password or exploit detail in a public issue.
