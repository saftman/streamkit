# Troubleshooting connection problems

Start with **Setup → Verify → Run setup verification** in the dashboard, or run:

```bash
streamkit setup verify
```

Each failed check shows the problem and suggested fixes. The terminal command exits with code 1 when any check fails; exit code 0 means all checks passed or were skipped.

## Where to look first

Run `streamkit diagnose` to check the installation before running setup. It reports StreamKit and Python versions, OS name, release and architecture, and checks for importable modules and readable, nonempty dashboard files. It works without a setup profile or network. It omits hostnames, file paths outside the package, environment values and credentials.

Use `streamkit diagnose --json` for JSON on stdout. Schema version 1 includes `status`, `streamkit_version`, `python_version`, `os` and a list of `checks`. Each check gives a `kind`, package-relative `name` and `status`. Exit code 0 means the installation checks passed. Code 2 means a check failed and includes an instruction on stderr to reinstall from an official download or source checkout. Share the report with a support request if you're comfortable sharing the reported OS details.

Use `streamkit setup diagnose` for a report about a saved setup. If your public alpha build lacks the top-level `streamkit diagnose` command, use a checkout of `main`.

| Check | What it tests |
| --- | --- |
| Configuration validation | Saved setup is valid and MediaMTX YAML can be generated. |
| Server availability | MediaMTX API on `127.0.0.1`, locally or through an explicitly configured SSH tunnel. |
| Ingest connectivity | RTMP TCP port, or SRT host resolution. SRT UDP reachability is skipped because it cannot be confirmed with a TCP probe. |
| OBS connectivity | obs-websocket 5 handshake, authentication and `GetSceneList`. |

For remote deployments without a tunnel, run `streamkit setup verify` on the relay host to check its loopback API.

## Monitor a remote relay through SSH

On the machine running StreamKit, forward a free local loopback port to the relay's MediaMTX API. If MediaMTX uses its default API port, run:

```bash
ssh -N -L 127.0.0.1:19997:127.0.0.1:9997 user@YOUR_RELAY
```

In StreamKit Setup, enable **Monitor remote MediaMTX through a local loopback tunnel**, enter `19997` as the tunnel port and run verification. Keep the SSH session open while monitoring. The forwarded port is for the MediaMTX API. Continue sending RTMP or SRT to the relay's regular ingest address.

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

## CLI input, preset and watchdog errors

The offline commands do not verify a connection to a relay or OBS. If you
see `error: ...` or a warning before you have even tried streaming, check
the input first.

| Symptom | What to check |
| --- | --- |
| Ingest URL is rejected | Check the scheme, host, port and target in the [ingest URL validation examples](../ingest-urls.md#validation-errors). The parser's default SRT port is not the generated relay's listening port. |
| SRT mode or latency is invalid | Check the [SRT and SRTLA parameters](../ingest-urls.md#srt-and-srtla-parameters). The mode describes the connection role, not the encoder or relay's actual settings. |
| Recommended bitrate exceeds the ceiling or leaves little headroom | See [ceiling warnings](../presets.md#ceiling-warnings). The ceiling is a warning threshold, not a bitrate cap that changes the selected preset or encoder. |
| Watchdog reports an invalid timestamp or status | Check the [heartbeat input format](../watchdog.md#input-records) and [invalid-input examples](../watchdog.md#invalid-input). Timestamps must not go backwards; use the documented status values. A late error can follow earlier action lines. |
| Watchdog emits no BRB action | Compare timestamps against the [drop and recovery examples](../watchdog.md#normal-drop-and-recovery). For a stalled live pipe, enable [silence detection](../watchdog.md#detect-a-silent-producer). The CLI prints BRB decisions for a separate OBS integration. |

A successful parse does not prove connectivity or authentication. Before
sharing output, see [masking before sharing](../ingest-urls.md#masking-before-sharing).
Plain `parse` includes the unmasked target; use `streamkit parse --mask` for
structured masked JSON or `streamkit mask` for a masked URL. Masking is partial:
review even masked output for visible host, application name, suffixes and
other values. Keep the original URLs, keys and raw error messages private.

## Dashboard does not start, or the port is already in use

The dashboard defaults to `127.0.0.1:8765`. If startup fails, read the reason
after `error: cannot start dashboard on ...`. An address-already-in-use
message means the selected address/port is occupied; other startup errors
can use the same prefix.

- If your dashboard is already running, open its existing local URL or stop
  your own instance normally before starting another.
- To use a different free local port, add `--host 127.0.0.1 --port 8766` to your
  dashboard command and open `http://127.0.0.1:8766/` instead. Choose another
  port if 8766 is also occupied.
- This is a dashboard port, not the RTMP/SRT listener or MediaMTX API port.
  Do not change relay settings or expose the dashboard publicly to solve a
  local port conflict.

For the available options, run from the repository root:

```sh
python -m streamkit dashboard --help
```

### Optional: reproduce a port conflict without your own setup

Run the following as a Python script from the repository root in a disposable
test environment with no dashboard token configured. It reserves a temporary
loopback port and gives the dashboard subprocess four temporary state/config
paths. No real relay, OBS instance, browser or stream is needed.

```python
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as folder, socket.socket() as occupied:
    base = Path(folder)
    occupied.bind(("127.0.0.1", 0))
    occupied.listen(1)
    port = occupied.getsockname()[1]
    command = [sys.executable, "-m", "streamkit", "dashboard",
               "--host", "127.0.0.1", "--port", str(port)]
    for name in ("registry", "alert", "setup", "state"):
        command += [f"--{name}-path", str(base / f"{name}.json")]
    result = subprocess.run(command, capture_output=True, text=True, timeout=10)
    print("exit:", result.returncode)
    print("stdout empty:", not result.stdout)
    print(result.stderr.strip())
```

Expected on the verified Linux runner: `exit: 2`, `stdout empty: True`,
followed by an error starting with
`error: cannot start dashboard on 127.0.0.1:` and the address-in-use reason.
The chosen port and operating-system error wording vary. The temporary socket
and folder are cleaned up when the script ends. This check was run on Linux;
it does not establish dashboard serving, browser rendering or live monitoring.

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

## Dashboard shows data but cannot switch the OBS scene

The local dashboard can display measured relay data when the MediaMTX API is
reachable, and can probe OBS and discover scenes. Unavailable measurements
do not mean the bitrate is zero. Manual scene switching is available in setup
step 4 after the explicit opt-in and a successful connection test. Automatic
OBS scene switching and remote encoder start/stop are not implemented:
BRB/Live automation overrides save and synchronize local state, rather than
sending a scene-switch command to OBS.
See [OBS configuration](obs-configuration.md#4-map-scenes-for-automation).

## BRB text source missing after import

The BRB generator writes an OBS scene collection JSON, not a live scene
switch. From the repository root, this fictional example prints a collection
with `Live` and `BRB` scenes:

```sh
python -m streamkit brb --text "Back soon"
```

The `BRB Text` source uses ID `text_gdiplus_v2` (Windows). If the text source
does not load in your OBS version on macOS or Linux, the library allows an
alternate ID, `text_ft2_source_v2`. The CLI does not expose a text-source-ID
option. This offline example prints JSON with the alternate ID:

```sh
python -c "import json; from streamkit.obs import brb_scene_collection; print(json.dumps(brb_scene_collection(text='Back soon', text_source_id='text_ft2_source_v2'), indent=2))"
```

Save the generated JSON to a new file if you intend to import it via **Scene
Collection → Import**. Check the result in your OBS version, and recreate the
text source in OBS if necessary. The JSON and source IDs can be checked
offline; actual import and rendering in OBS on any OS were not tested here.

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
- unmasked ingest output, raw URL diagnostics or unreviewed masked output

## Reset or edit setup

- Edit individual settings by returning to any wizard step or using `streamkit setup` again.
- Non-interactive setup: `streamkit setup --answers answers.json` (see the CLI help for supported fields).
- To start over, delete the setup file (`~/.streamkit/setup.json` by default) and run the wizard again. Deleting the file does not delete a generated `mediamtx.yml`.
