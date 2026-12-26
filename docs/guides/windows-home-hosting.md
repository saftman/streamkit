# Windows home hosting

Run MediaMTX and StreamKit on a Windows 10 or 11 computer at home. A phone or hardware encoder on the same Wi-Fi publishes to the computer's LAN address.

## Before you start

- StreamKit installed from a release or from source. The release includes `streamkit.exe`; from source use `py -3.11 -m streamkit`.
- MediaMTX Windows release downloaded from https://github.com/bluenviron/mediamtx/releases.
- The computer's LAN IPv4 address. Open a terminal and run `ipconfig`; look for the IPv4 address under your Wi-Fi or Ethernet adapter, for example `192.168.1.20`.
- A router that allows devices on the same network to reach each other.

## 1. Configure the setup

Run the dashboard:

```powershell
.\streamkit.exe dashboard
```

Or from source:

```powershell
py -3.11 -m streamkit dashboard
```

Open `http://127.0.0.1:8765/`, choose **Setup**, and select **Run on this computer** (or **Home server** if another computer on your network hosts the relay).

In step 3:

- **Server address**: use the computer's LAN IP (for example `192.168.1.20`) if a phone or separate encoder will connect. Use `127.0.0.1` only for OBS on the same computer.
- Keep RTMP port `1935` and SRT port `8890` unless they are already used.
- Set or generate a stream key. Leave the backup path off unless you plan to use source failover.

Finish steps 4 to 5 if you use OBS. Use **Download MediaMTX config** in step 6 and save `mediamtx.yml` in the MediaMTX folder.

The generated config binds RTMP and SRT to `0.0.0.0` and keeps the API on `127.0.0.1:9997` and metrics on `127.0.0.1:9998`.

## 2. Start MediaMTX

Extract the MediaMTX Windows archive and run it from the folder that contains your generated `mediamtx.yml`:

```powershell
.\mediamtx.exe mediamtx.yml
```

Keep this terminal open while streaming. If Windows Firewall asks for network access, allow **Private networks**.

If you use the command line setup instead of the dashboard:

```powershell
py -3.11 -m streamkit setup
py -3.11 -m streamkit setup relay --out mediamtx.yml
py -3.11 -m streamkit setup verify
```

## 3. Allow the ingest ports in Windows Firewall

Run PowerShell as Administrator and add rules for the ports in your setup. Only allow private networks unless you really need public access.

```powershell
New-NetFirewallRule -DisplayName "StreamKit RTMP ingest" -Direction Inbound -Protocol TCP -LocalPort 1935 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "StreamKit SRT ingest" -Direction Inbound -Protocol UDP -LocalPort 8890 -Action Allow -Profile Private
```

Use different port numbers if you changed them in step 3.

Do not open the dashboard port `8765`, MediaMTX API `9997` or metrics `9998` to the internet. They have no remote authentication and are meant for local use only.

## 4. Stream from a phone or OBS on the same network

- **Phone**: connect the phone to the same Wi-Fi and enter the RTMP or SRT details from the wizard step 3 using the LAN IP. See [Smartphone encoder setup](smartphone-encoder.md).
- **OBS on this computer**: use server `rtmp://127.0.0.1:1935/` and the stream key from step 3. See [OBS configuration](obs-configuration.md).

## 5. Verify

With MediaMTX running, open the dashboard Verify step and choose **Run setup verification**. On this computer both the server API and ingest port checks can run.

Typical failures:

- **Server availability failed**: MediaMTX is not running with the generated config, or the API port differs.
- **Ingest connectivity failed**: MediaMTX is stopped, the port is blocked by firewall, or the server address is wrong. Use `127.0.0.1` for a local check; use the LAN IP in the encoder.
- **Phone cannot connect**: some guest Wi-Fi networks block client-to-client traffic. Use the main home network or check router isolation settings.

## Tested and not tested

The generated config was validated with MediaMTX v1.23.0 and tested locally with synthetic RTMP and SRT streams. The Windows firewall commands, real phones and router isolation behavior were not executed on physical hardware for this guide. Check the result on your own network.
