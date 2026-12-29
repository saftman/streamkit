# Linux VPS hosting

Run MediaMTX on a Linux VPS or cloud server with a public IP address. StreamKit runs on the same server for setup and verification, or on your own computer with the VPS address in the ingest settings.

## Before you start

- A Linux VPS with a public IPv4 address or hostname.
- SSH access and a user with `sudo`.
- StreamKit installed on the VPS (from source with Python 3.9+, or the Linux release).
- MediaMTX Linux release from https://github.com/bluenviron/mediamtx/releases.

The examples use Ubuntu/Debian-style paths and `ufw`. Cloud providers also have their own firewall or security group; open the ingest ports there too.

## 1. Configure the setup on the VPS

SSH into the server and run:

```bash
python3 -m streamkit dashboard --host 127.0.0.1 --port 8765
```

From your own computer, open an SSH tunnel so the dashboard stays private:

```bash
ssh -L 8765:127.0.0.1:8765 user@YOUR_SERVER
```

Then open `http://127.0.0.1:8765/` on your computer and choose **Setup**. Select **VPS or cloud server**.

In step 3:

- **Server address**: the VPS public IP or hostname that your encoder will use.
- RTMP port `1935` and SRT port `8890` (change them if needed).
- Set a real stream key. Avoid the default name on a public server.
- Enable a backup path only if you need source failover.

In step 6, choose **Download MediaMTX config** and save it on the VPS as `mediamtx.yml`, or run the CLI on the VPS:

```bash
python3 -m streamkit setup
python3 -m streamkit setup relay --out mediamtx.yml
chmod 600 mediamtx.yml
```

`mediamtx.yml` contains your stream keys. Keep it readable only by your user.

The generated config keeps the MediaMTX API on `127.0.0.1:9997` and metrics on `127.0.0.1:9998`. Do not expose those ports publicly.

## 2. Start MediaMTX

For a first test, start it in the foreground:

```bash
./mediamtx mediamtx.yml
```

To keep it running after logout, create a systemd unit. This unit is an example; adjust paths and the user name.

```ini
# /etc/systemd/system/mediamtx.service
[Unit]
Description=MediaMTX relay for StreamKit
After=network.target

[Service]
User=streamkit
WorkingDirectory=/opt/mediamtx
ExecStart=/opt/mediamtx/mediamtx /opt/mediamtx/mediamtx.yml
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now mediamtx
sudo systemctl status mediamtx
```

## 3. Open only the ingest ports

With `ufw`:

```bash
sudo ufw allow 1935/tcp comment 'StreamKit RTMP ingest'
sudo ufw allow 8890/udp comment 'StreamKit SRT ingest'
sudo ufw status
```

Open the same ports in your cloud provider's firewall or security group. Replace the port numbers if you changed them in setup. BELABOX publishes through SRTLA to a separate receiver, not directly to MediaMTX; if you use BELABOX, follow the [BELABOX and SRTLA gateway guide](encoders/belabox-srtla.md).

Do not open port `8765` (dashboard), `9997` (MediaMTX API) or `9998` (metrics) to the internet. They are local-only and have no remote authentication.

## 4. Verify

Run verification on the VPS itself so it can reach the loopback API:

```bash
python3 -m streamkit setup verify
```

From a different computer, the wizard cannot check the VPS loopback API and reports server availability as skipped. The ingest port check still tests the public address from where it runs.

After verification, start a test stream from OBS or an encoder using the VPS address:

- OBS/RTMP: server `rtmp://YOUR_SERVER:1935/`, stream key from step 3.
- SRT: full `srt://YOUR_SERVER:8890?streamid=publish:STREAM_KEY&latency=120` URL.

On the VPS, check the local API while streaming:

```bash
curl -s http://127.0.0.1:9997/v3/paths/list
```

The path should report `"ready": true`. Do not paste this raw response into public reports; it contains path names, which are treated as stream keys.

## 5. Troubleshooting on a VPS

- **Connection refused**: MediaMTX is not running, or the port does not match the config.
- **Timeout from outside, works locally**: cloud firewall or host firewall is blocking TCP 1935 or UDP 8890.
- **SRT fails while RTMP works**: SRT uses UDP. Check both the host firewall and the cloud firewall for UDP.
- **Server availability check fails locally**: MediaMTX is not running, or you changed `api_port` in setup without changing MediaMTX.
- Keep secrets out of support requests: use `streamkit setup diagnose --verify --out report.json`. Stream keys and passwords are removed, and verification data does not include raw path names.

## Tested and not tested

The generated config was validated with MediaMTX v1.23.0 and tested locally with synthetic RTMP/SRT streams. The systemd unit, `ufw` commands and a real cloud VPS were not executed as part of this onboarding work. Treat provider-specific firewall steps as a checklist and confirm them on your server.
