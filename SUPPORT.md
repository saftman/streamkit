# Support

Use this guide when a streamkit helper, the local dashboard, or an OBS integration does not behave as expected.

## Before opening an issue

1. Check the [README](README.md) for the current command and dashboard guidance.
2. Search existing issues for the same helper, protocol, or error message.
3. Retry with the smallest command or configuration that reproduces the problem.
4. Note whether the problem affects RTMP, SRT, SRTLA, obs-websocket, a scene collection, or the stream-drop watchdog.

## Information to include

Include the streamkit version or commit, the Python version, your operating system, the OBS version when relevant, the command you ran, and the complete error message.

## Protect stream secrets

Never post a real stream key, ingest URL with a secret, obs-websocket password, or token in an issue. Replace secrets with a placeholder such as `STREAM_KEY` before sharing a command, log, screenshot, or configuration file. If a secret was posted publicly, rotate it with the provider straight away.

## Other routes

Follow [CONTRIBUTING.md](CONTRIBUTING.md) for code changes. Follow [SECURITY.md](SECURITY.md) for a suspected security vulnerability instead of opening a public issue with exploit details.
