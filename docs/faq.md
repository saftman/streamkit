# Frequently asked questions

## What is StreamKit?

StreamKit is a free, open-source (MIT) local toolkit for IRL streaming with OBS Studio and a MediaMTX relay. It helps you parse and mask ingest URLs, generate relay configs, get bitrate presets, probe OBS over obs-websocket 5, create BRB scene collections and overlays, run a stream-drop watchdog, and inspect stream health in a local dashboard.

## Does StreamKit need an internet connection or an account?

No StreamKit account, cloud service or telemetry is used. Parsing, masking, presets, relay config generation, presets, scene collection generation and the watchdog work offline. Network access is needed only for services you choose to connect: MediaMTX on loopback, an OBS WebSocket endpoint, or a streaming target that receives the relay's forwarded stream.

## Does StreamKit replace OBS or MediaMTX?

No. StreamKit sits beside them. MediaMTX accepts the encoder's RTMP/SRT ingest and forwards it to your destination. OBS handles scenes and sources. StreamKit helps configure and monitor those tools and prepares supporting files such as relay configs, scene collections and browser overlays. It does not bundle OBS, MediaMTX, FFmpeg or an SRTLA gateway.

## Which ingest protocols and encoders are covered?

StreamKit parses `rtmp://`, `rtmps://`, `srt://` and `srtla://` URLs, masks stream keys and offers documented encoder profiles for OBS Studio, Moblin, Larix Broadcaster, BELABOX and generic RTMP/SRT encoders. SRTLA needs a separate SRTLA receiver/gateway that outputs plain SRT. See [ingest URL reference](ingest-urls.md) and [encoder guides](guides/smartphone-encoder.md).

## What works in the current alpha?

The dashboard includes first-run setup, measured local MediaMTX relay monitoring, an OBS WebSocket 5 probe with scene discovery, local dashboard alerts, synced automation preferences and a consistent mobile layout. Live OBS scene switching, encoder start/stop, OBS audio controls, remote relay monitoring without a local tunnel, recordings and plugins are not connected yet; controls that are not connected say so or are disabled. See [ROADMAP.md](../ROADMAP.md) and the [latest release notes](releases/v0.3.0-alpha.md).

## How are stream keys, passwords and tokens handled?

Setup stores stream keys and OBS passwords in a private local file, `~/.streamkit/setup.json` by default (mode `0600` where supported). They are masked in state snapshots, safe exports and diagnostic reports. The Stream Sources page reveals full endpoints only after an explicit dashboard request and keeps them in memory for the session. The optional dashboard token for remote access is stored in browser session storage, not `localStorage`. An optional overlay token typed into the Overlays page is also kept only in session storage and placed in the Browser Source URL fragment, so treat that copied URL as a secret. Generated `mediamtx.yml` files can still contain stream keys, so keep them private. Read [SECURITY.md](../SECURITY.md) before exposing the dashboard beyond loopback.

## How do I access the dashboard from a phone or another device?

Use the CLI version, not the desktop app. Set `STREAMKIT_DASHBOARD_TOKEN` (at least 16 characters) and bind to a non-loopback host, for example `STREAMKIT_DASHBOARD_TOKEN=replace-with-a-long-random-token streamkit dashboard --host 0.0.0.0 --port 8765 --tls-cert cert.pem --tls-key key.pem`. Without TLS the token travels unencrypted, so use TLS or a trusted TLS tunnel. Host-header validation and browser security headers are still open in issue #28; do not expose the dashboard to untrusted networks.

## Can an OBS Browser Source show connection warnings on a token-protected dashboard?

Yes. Start StreamKit with `STREAMKIT_OVERLAY_TOKEN` (at least 16 characters and different from `STREAMKIT_DASHBOARD_TOKEN`), then enter the same overlay token in the dashboard's **Library → Overlays** page and copy the Browser Source URL. The overlay token is read-only: it can fetch only connection status and bitrate, not dashboard-control APIs. Remove `STREAMKIT_OVERLAY_TOKEN` and restart to disable it. Use HTTPS or a trusted TLS tunnel for remote connections. See [OBS configuration](guides/obs-configuration.md#add-automatic-bitrate-warnings).

## How can I try it without a streaming account?

Start the local dashboard with `python -m streamkit dashboard` (or the desktop app) and use the dashboard without connecting external services. Pages that require a relay or OBS show honest unavailable states and the setup wizard can test loopback endpoints. To see measured bitrate, follow [Test a local stream](guides/local-test-stream.md) using FFmpeg and MediaMTX with synthetic test video and a throwaway stream key.

## Which Python versions and platforms are supported?

Source installs need Python 3.9 or newer and the runtime uses only the standard library. Standalone desktop and CLI builds exist for Windows x64, Linux x64 and macOS arm64 for the current `v0.3.0-alpha` prerelease. CI tests Python 3.9–3.13 on Ubuntu and runs Windows tests for 3.11 and 3.13. See the [README](../README.md#supported-platforms) for the current download matrix.

## How do I contribute or get help?

Pick an available [good first issue](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22good+first+issue%22), comment with your plan and wait for assignment before starting. The [contributor quickstart](quickstart.md) covers setup on Windows, Linux and macOS; [CONTRIBUTING.md](../CONTRIBUTING.md) explains the claim and review rules. For help, use [Discussions](https://github.com/saftman/streamkit/discussions) or the [troubleshooting guide](guides/troubleshooting.md).

## How do I report a bug or a security problem?

For bugs, open a GitHub issue with the StreamKit version or commit, Python version, OS, OBS/MediaMTX versions if relevant, steps and sanitised output. Never post real stream keys or passwords; use synthetic placeholders. For suspected vulnerabilities, follow [SECURITY.md](../SECURITY.md) and use GitHub private vulnerability reporting instead of a public issue.
