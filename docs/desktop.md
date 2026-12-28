# StreamKit Desktop

StreamKit Desktop is the no-CLI version of the local dashboard. It starts the dashboard server on `127.0.0.1:8765` (or the next free port when 8765 is busy) and opens the dashboard in your default browser. No terminal commands or Python installation are needed.

## Download and start

Choose a version on [GitHub Releases](https://github.com/saftman/streamkit/releases) and download the desktop archive for your platform. Match the filename ending below.

| Platform | Release asset | Start |
| --- | --- | --- |
| Windows x64 | `-windows-x64-desktop.zip` | Extract and double-click `StreamKit.exe`. |
| Linux x64 | `-linux-x64-desktop.tar.gz` | Extract and double-click `StreamKit` or `StreamKit.desktop` (allow launching if asked). |
| macOS arm64 | `-macos-arm64-desktop.zip` | Extract and open `StreamKit.app`. |

The desktop builds are not code-signed. Verify the SHA256 checksum before you allow an unsigned app to run. On Windows SmartScreen may show **More info → Run anyway**. On macOS use **System Settings → Privacy & Security → Open Anyway** after checking the checksum.

## How it behaves

- Starts the same local dashboard server and background MediaMTX monitoring as `streamkit dashboard`.
- Skips any port that another application already owns (ports are checked exclusively on Windows) and tries the next free port.
- Opens the browser automatically only after `GET /api/health` confirms that the page belongs to this StreamKit process (`service` and `instance_id`). A different application's page is never opened.
- Writes data to `~/.streamkit/` (the same location as the CLI).
- Writes startup errors to `~/.streamkit/desktop.log`. On Windows a message box also shows startup errors.
- Stops when the app is closed (Windows window close or `Ctrl+C` in a terminal) or when the dashboard sends shutdown.

Optional developer flags exist for scripts and smoke tests: `--port <port>` and `--no-browser`. You do not need them for normal use.

## Limits

The desktop version always binds to `127.0.0.1` with no authentication. For access from another device, use the CLI version and follow the [remote dashboard setup](faq.md#how-do-i-access-the-dashboard-from-a-phone-or-another-device).

See the release notes for the full list of unconnected features. Live OBS scene switching, encoder start/stop, recordings and plugins are not connected yet.
