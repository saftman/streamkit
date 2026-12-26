# Troubleshooting connection problems

Start with **Setup → Verify → Run setup verification** in the dashboard, or run:

```bash
streamkit setup verify
```

Each failed check shows the problem and suggested fixes. The terminal command exits with code 1 when any check fails; exit code 0 means all checks passed or were skipped.

## Where to look first

| Check | What it tests |
| --- | --- |
| Configuration validation | Saved setup is valid and MediaMTX YAML can be generated. |
| Server availability | MediaMTX API on `127.0.0.1` (local deployments only). |
| Ingest connectivity | RTMP TCP port, or SRT host resolution. SRT UDP reachability is skipped because it cannot be confirmed with a TCP probe. |
| OBS connectivity | obs-websocket 5 handshake, authentication and `GetSceneList`. |

Remote deployments (home server, VPS, hybrid) report server availability as skipped because the MediaMTX API listens only on the relay host's loopback interface. Run `streamkit setup verify` on the relay host itself, or use an SSH tunnel to port 9997.

## Server availability fails

- Confirm MediaMTX is running with the generated `mediamtx.yml`.
- Check that the API port in setup matches `apiAddress` in `mediamtx.yml` (default `127.0.0.1:9997`).
- Check that no other program uses the API port.
- Do not expose the API port to the internet. Use it locally or through SSH.

## Ingest connectivity fails

**RTMP (TCP)**

- Confirm MediaMTX is running.
- Check that the RTMP port in the encoder matches `rtmpAddress` in `mediamtx.yml` (default 1935).
- Allow TCP 1935 in Windows Firewall, `ufw` or the cloud security group.
- If the encoder is on another device, test and configure the relay's LAN or public address, not `127.0.0.1`.
- A timeout on a closed local port can appear as `timeout` on Windows; check MediaMTX first.

**SRT (UDP)**

- SRT uses UDP. The automated check only resolves the host name; it cannot confirm UDP reachability.
- Allow UDP 8890 in all firewalls.
- Use the full URL with `streamid=publish:STREAM_KEY` and a latency value, for example `latency=120`.
- Test with a real encoder stream and check the MediaMTX path list.

## OBS WebSocket problems

| Error code | Likely cause | Fix |
| --- | --- | --- |
| `connection_refused` | OBS is closed or the WebSocket server is disabled. | Open OBS → Tools → WebSocket Server Settings → enable the server. Check the port (default 4455). |
| `timeout` | Wrong host, firewall, VPN or OBS not listening. | Use `127.0.0.1` when OBS is on the same computer. Allow OBS through the firewall on a private network. |
| `auth_required` | OBS requires a password and none was provided. | Enter the OBS WebSocket password in setup step 4. |
| `auth_failed` | Wrong OBS password. | Re-enter the exact password from OBS and test again. |
| `tls_error` | TLS enabled in StreamKit but OBS has a self-signed certificate. | Turn TLS off unless OBS uses a trusted certificate. |
| `host_not_found` | OBS host name cannot be resolved. | Check the host name or IP address. |
| `request_failed` | OBS rejected `GetSceneList`. | Check the OBS version supports obs-websocket 5, then retry. |
| `connection_closed` | OBS closed the connection during the test. | Retry; check OBS logs if it repeats. |

The probe never includes the OBS password in its response.

## Phone or encoder cannot connect

- Use the relay computer's LAN IP for home hosting, or the public IP/hostname for a VPS.
- Put the phone on the same Wi-Fi; guest networks often block client-to-client traffic.
- Check the protocol: the generated relay accepts RTMP and SRT only. It does not accept RTMPS, SRTLA, RIST, WHIP, NDI or WebRTC.
- BELABOX/SRTLA needs a separate SRTLA receiver that outputs SRT to the relay.
- Check that the stream key matches exactly; a wrong path still connects at the TCP level but the stream does not appear on the expected path.
- Keep the app in the foreground while testing if the phone limits background network use.

## Verification is "partial" or "failed"

- `ok`: every check passed.
- `partial`: no check failed, but one or more checks were skipped (for example SRT UDP or remote API). Start a test stream to confirm.
- `failed`: at least one check failed. Use the troubleshooting list in the report.

Verification is saved as complete only when the status is `ok`. Changing any setting removes the saved verification until you verify again.

## Share a diagnostic report safely

Use the dashboard **Download diagnostic report** button, or:

```bash
streamkit setup diagnose --out streamkit-diagnostic.json
```

Add `--verify` to include fresh connectivity checks:

```bash
streamkit setup diagnose --verify --out streamkit-diagnostic.json
```

The report removes stream keys, backup stream keys and the OBS password (`***`), uses fully redacted endpoint URLs (`***`), and never includes raw MediaMTX path names. Review the file before sharing anyway.

Use **Export safe configuration** or `streamkit setup export --out streamkit-setup-export.json` to share settings without secrets.

Do not share:

- `mediamtx.yml` (it contains your stream keys)
- output of `streamkit setup show --reveal`
- screenshots showing a revealed stream key or password
- raw `/v3/paths/list` responses from MediaMTX

## Reset or edit setup

- Edit individual settings by returning to any wizard step or using `streamkit setup` again.
- Non-interactive setup: `streamkit setup --answers answers.json` (see the CLI help for supported fields).
- To start over, delete the setup file (`~/.streamkit/setup.json` by default) and run the wizard again. Deleting the file does not delete a generated `mediamtx.yml`.
