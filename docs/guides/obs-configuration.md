# OBS configuration

## Receive a phone feed in OBS

For a relay on the OBS computer, use the optional [StreamKit Phone plugin for Windows x64](../../plugins/obs/README.md) with OBS 32.2.2. **Tools → StreamKit: Add phone input** creates a local SRT Media Source in the current scene. You can also add a Media Source manually with the local read URL. Keep the platform destination in OBS. The custom RTMP output instructions below are for sending from OBS to a relay, the opposite direction.


Connect OBS Studio to your StreamKit relay and to the dashboard's setup checks.

## 1. Enable the OBS WebSocket server

In OBS open **Tools → WebSocket Server Settings** (the exact menu name can differ slightly by OBS version).

- Enable **Enable WebSocket server**.
- Note the port. The default is `4455`.
- Set a password, or copy the one OBS generated.
- Keep TLS off unless you have a trusted certificate. OBS uses a self-signed certificate by default.

## 2. Fill in setup step 4

In the StreamKit dashboard open **Setup → Connect OBS**:

- **OBS WebSocket address**: `127.0.0.1` if OBS runs on the same computer as StreamKit. If OBS runs on another computer, enter that computer's IP or hostname.
- **Port**: `4455` unless you changed it in OBS.
- **Secure password**: type the OBS WebSocket password. It is sent to your local StreamKit backend, masked in the browser, and never returned in setup API responses or diagnostic reports.
- Leave **Use TLS** off unless OBS uses a trusted certificate.

Choose **Test OBS connection & discover scenes**. A successful test shows the obs-websocket version, the current program scene and the scene names OBS returned. The scene names become suggestions in setup step 5.

The connection test uses an obs-websocket 5 handshake and a `GetSceneList` request. It was verified on Windows with OBS Studio 32.2.2, obs-websocket 5.7.4 and a local test collection. If the test fails, see [Troubleshooting](troubleshooting.md#obs-websocket-problems).

### Manual scene switching (opt-in)

Scene discovery is read-only. To switch the active program scene from setup, enable **Allow manual OBS scene switching from this dashboard** and save. After a successful OBS connection test, the discovered scenes appear as buttons. Each click sends `SetCurrentProgramScene` to `POST /api/setup/obs/scene` with the `setup:write` action header; the server checks the saved opt-in and rejects requests while it is off. OBS responses and connection failures are shown in the result panel, and the OBS password is never returned or logged. Automatic scene switching from the reliability engine is still not connected.

## Add automatic bitrate warnings

Open **Library → Overlays** and choose **Warnings only** or **Warnings and live bitrate** under **Live connection overlay**. The preview selector shows example states and has no effect on the copied URL.

1. Copy the Browser Source URL.
2. On the machine running StreamKit, add a **Browser** source above your video in OBS. Leave **Local file** unchecked and paste the URL.
3. Match the source to the OBS canvas, for example **1920 ? 1080** for landscape or **1080 ? 1920** for portrait. Choose **Transform ? Fit to screen**. If you previously used a 400 ? 100 source, resize it and reset its placement so the text is centered on the full frame.

**Warnings only** shows white text at the bottom center over transparent video. **Low Bitrate** appears after roughly four seconds below your configured threshold. **No Signal** appears when the relay confirms a disconnect. The text disappears on recovery or when measurements go stale. Choose **Warnings and live bitrate** to include the measured rate.

![Low Bitrate text centered near the bottom of an example street scene](../assets/connection-overlay-text.jpg)

Chromium preview with an RTMP test signal. The example photo is [Shibuya crossing by Syced](https://commons.wikimedia.org/wiki/File:Shibuya_crossing_%2812214%29.jpg) ([CC0](https://creativecommons.org/publicdomain/zero/1.0/)). The photo is only used in this guide. The [earlier OBS check](https://github.com/saftman/streamkit/pull/168) used the previous layout.

For a local dashboard without a token, keep StreamKit and MediaMTX running on the OBS machine and use the copied URL.

For a token-protected or remote dashboard, start StreamKit with a separate read-only overlay token. It must be at least 16 characters and different from the dashboard token. For example, over HTTPS:

```bash
STREAMKIT_DASHBOARD_TOKEN=replace-with-a-long-random-token \
STREAMKIT_OVERLAY_TOKEN=replace-with-a-different-long-random-token \
streamkit dashboard --host 0.0.0.0 --tls-cert cert.pem --tls-key key.pem
```

Use HTTPS or a trusted TLS tunnel for remote connections, because the overlay token protects access to live status. In **Library → Overlays**, enter the same overlay token in **Overlay access token** and copy the Browser Source URL. The token is stored in the URL fragment (`#token=...`), so the page request does not include it. The overlay sends it in the `X-Streamkit-Overlay-Token` header only to the read-only status endpoint. Never put the dashboard token, an ingest key or the OBS password in the Browser Source URL.

The overlay still shows only **Low bitrate**, recovery and **No signal**. It cannot call dashboard-control APIs or read detailed monitoring responses. To disable overlay access, remove `STREAMKIT_OVERLAY_TOKEN` and restart StreamKit. Existing Browser Source URLs then stop receiving measurements. Local Browser Source URLs and standalone HTML overlays work as before.

## Add a standalone browser overlay

On the main branch, open **Library → Overlays** in StreamKit. Choose **Be right back**, **Stream offline** or **Low bitrate**. Enter an optional headline and pick a background and canvas. Use **Download HTML** to save the preview as a standalone file.

1. In the OBS scene where the overlay should appear, add a **Browser** source.
2. Select **Local file** and choose the downloaded file.
3. Use **1920 × 1080** for landscape or **1080 × 1920** for portrait. Place the Browser source above the video source. The Low bitrate preset places text at the bottom center with a transparent background by default. Choose a dark background only for a full-screen interruption.

The file uses local fonts and needs no server, credentials or network. The selected scene and source visibility determine when it appears.

From a terminal, use `streamkit overlay brb --text "Back in five" --background transparent --out brb.html`. Use `offline` or `lowbitrate` for the other presets. Without `--out`, the command prints HTML. It will refuse to replace a file that already exists.

## Generated BRB scene collections

`streamkit brb` generates a JSON scene collection (`Live` and `BRB` scenes) and defaults to `text_gdiplus_v2` on every OS.

To generate a FreeType collection for Linux or macOS, pass `--text-source text_ft2_source_v2`:

```bash
streamkit brb --text "StreamKit local preview" --text-source text_ft2_source_v2 --out brb.json
```

JSON output for `--text-source text_ft2_source_v2` is verified by unit tests; live OBS Studio import on Linux and macOS is untested.

To import and verify the default collection in OBS Studio on Windows:

1. Generate a throwaway collection: `streamkit brb --text "StreamKit local preview" --out brb.json`.
2. In OBS Studio, open **Scene Collection → Import**, add `brb.json` (or place it in `%APPDATA%\obs-studio\basic\scenes\`), and select it under **Scene Collection**.
3. Click the **BRB** scene in the **Scenes** dock to confirm **BRB Text** renders on the canvas and check **Help → Log Files** for any missing-source warnings.
4. Close and reopen OBS Studio without CLI flags to confirm the collection, scenes, and text source persist.

| OS | OBS Version | Text Source ID | `Live` & `BRB` Names | Text Visibility | Missing-Source Warnings | Persistence After Restart | Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| Windows (64-bit) | OBS Studio 33.0.3 | `text_gdiplus_v2` | Pass (`Live`, `BRB`) | Pass (`StreamKit local preview` rendered) | None | Pass (collection & scenes retained) | **Tested** |
| macOS / Linux | Any | `text_ft2_source_v2` | — | — | — | — | **Untested** |

### Portable OBS Studio on Windows (x64)

To prepare an isolated portable OBS Studio instance (`33.0.3`) with `portable_mode.txt`, a disposable `StreamKit` profile, and `Live`, `Low bitrate`, and `BRB` scenes without touching your existing `%APPDATA%\obs-studio` settings:

```bash
streamkit setup portable-obs --dest C:\OBS-Portable
```

To use an already downloaded official Windows x64 ZIP instead of downloading:

```bash
streamkit setup portable-obs --dest C:\OBS-Portable --zip-path C:\Downloads\OBS-Studio-33.0.3-Windows-x64.zip
```

StreamKit verifies the published SHA-256 checksum before extraction, rejects unsafe archive paths, never stores stream keys or Twitch credentials, and keeps OBS WebSocket disabled/loopback-only by default. If you move the portable folder to a new path, keep `portable_mode.txt` next to `bin\64bit\obs64.exe` and verify that the `StreamKit Connection Overlay` browser source points to your local StreamKit dashboard URL (or `config\obs-studio\StreamKit-overlay-fallback.html` when telemetry is offline). Pass `--launch` only when you intentionally want to open portable OBS after setup.

![Cropped OBS Studio 33.0.3 BRB scene preview on Windows](../screenshots/obs-brb-windows-preview.png)

## 3. Send OBS to the relay

In OBS open **Settings → Stream**:

- **Service**: Custom
- **Server**: use the wizard's **OBS server** value, for example `rtmp://127.0.0.1:1935/`
- **Stream key**: use the wizard's **OBS stream key** copy button

The copy button reveals the stream key only in the browser clipboard. Do not paste it into screenshots or public reports.

After starting the stream, check **Test stream instructions** from setup step 6. For a local relay, open `http://127.0.0.1:9997/v3/paths/list` on the relay computer and check that your configured path reports `ready: true`.

OBS also supports SRT output in versions with the SRT output feature. The generated relay accepts SRT, but check your OBS version's SRT settings and use the full SRT URL from step 3. This guide does not claim a specific OBS version was tested for SRT output.

## 4. Map scenes for automation

In setup step 5 choose scene names for:

- Live scene
- BRB scene
- Connection lost scene
- Reconnecting scene

These mappings are saved for the reliability engine. The setup wizard validates the connection and discovers scenes, and can switch a scene manually only after the opt-in in step 4. Automatic scene switching from the reliability engine is still not connected; keep that limitation in mind when testing automation.

## Common OBS settings that cause failures

- WebSocket server disabled in OBS → connection refused or timeout.
- Wrong password → authentication failed. Re-enter the password in setup step 4 and test again.
- Different port in OBS and StreamKit → connection refused or timeout.
- TLS enabled in StreamKit while OBS uses a self-signed certificate → TLS error. Turn TLS off.
- Windows Firewall blocking OBS on another computer → timeout. Allow OBS on the private network.
- OBS on another computer: `127.0.0.1` points to the StreamKit computer, not the OBS computer. Use the OBS computer's LAN IP.
