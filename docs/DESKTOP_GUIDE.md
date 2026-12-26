# StreamKit Desktop — quick start

This package is the **desktop version** of StreamKit. You do not need a terminal or any commands to use it.

## Start

1. Extract the archive to a folder you can write to (for example Documents/StreamKit).
2. Start the app:
   - **Windows:** double-click `StreamKit.exe`. If Windows SmartScreen warns about an unknown publisher, select **More info → Run anyway** only after you verified the file with `SHA256SUMS.txt`.
   - **Linux:** double-click `StreamKit` (choose **Run** if asked) or `StreamKit.desktop` (choose **Allow launching** if asked). If your file manager only opens the folder, run `./StreamKit` once in a terminal from that folder.
   - **macOS:** open `StreamKit.app`. If macOS blocks the unsigned app, open **System Settings → Privacy & Security** and click **Open Anyway** only after you verified the file with `SHA256SUMS.txt`.
3. StreamKit starts a local dashboard on `127.0.0.1:8765` (or the next free port) and opens it in your default browser.

Keep the app running while you use the dashboard. Close the app window (or press `Ctrl+C` in a terminal) to stop it. On Windows the desktop app runs without a console window. If it cannot start, details are written to `~/.streamkit/desktop.log`.

## What it does

- Shows the same local dashboard as `streamkit dashboard`, including real-time sync between desktop and mobile browsers on your local network if you use the CLI version with a token.
- Needs no StreamKit account, no cloud service and no telemetry. Your data stays on this computer in `~/.streamkit/`.
- Opens a browser tab automatically. No command line options are required.

## What is not connected yet

- Live OBS scene switching is not connected. OBS Control tests the OBS WebSocket connection and lists scenes, but scene buttons are disabled.
- Stream start/stop and encoder control are not connected. Use your encoder and relay.
- Local MediaMTX monitoring works when the relay API is reachable on this computer. Remote relay monitoring is shown as unavailable.
- Recordings and plugins are listed as unavailable/planned.
- Alerts are local dashboard alerts only. External chat/email/webhook alerts are not included.

## Desktop vs CLI

The release also contains separate **CLI versions** (`streamkit` executable and portable archives). Use the CLI version for terminal tools, automation, custom `--host`/`--port`, TLS or remote access. The desktop version is only for starting the local dashboard without typing commands.
