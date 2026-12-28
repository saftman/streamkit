# StreamKit Desktop

StreamKit Desktop is the no-CLI version of the local dashboard. It starts the dashboard server on `127.0.0.1:8765` (or the next free port when 8765 is busy) and opens the dashboard in your default browser. No terminal commands or Python installation are needed.

## Download and start

Download the archive for your platform from the [public v0.3.0-alpha release](https://github.com/saftman/streamkit/releases/tag/v0.3.0-alpha).

| Platform | Release asset | Start |
| --- | --- | --- |
| Windows x64 | `streamkit-v0.3.0-alpha-windows-x64-desktop.zip` | Extract and double-click `StreamKit.exe`. |
| Linux x64 | `streamkit-v0.3.0-alpha-linux-x64-desktop.tar.gz` | Extract and double-click `StreamKit` or `StreamKit.desktop` (allow launching if asked). |
| macOS arm64 | `streamkit-v0.3.0-alpha-macos-arm64-desktop.zip` | Extract and open `StreamKit.app`. |

The desktop builds are not code-signed. Verify the SHA256 checksum before you allow an unsigned app to run. On Windows SmartScreen may show **More info → Run anyway**. On macOS use **System Settings → Privacy & Security → Open Anyway** after checking the checksum.

## How it behaves

- Starts the same local dashboard server and background MediaMTX monitoring as `streamkit dashboard`.
- Opens the browser automatically after the local server is ready.
- Writes data to `~/.streamkit/` (the same location as the CLI).
- Writes startup errors to `~/.streamkit/desktop.log`. On Windows a message box also shows startup errors.
- Stops when the app is closed (Windows window close or `Ctrl+C` in a terminal) or when the dashboard sends shutdown.

Optional developer flags exist for scripts and smoke tests: `--port <port>` and `--no-browser`. You do not need them for normal use.

## Limits

The desktop version always binds to `127.0.0.1` with no authentication. For remote access, mobile control from another device, custom ports or TLS, use the CLI version:

```bash
streamkit dashboard --host 0.0.0.0 --port 8765
```

See the release notes for the full list of unconnected features. Live OBS scene switching, encoder start/stop, recordings and plugins are not connected yet.
