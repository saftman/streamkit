# StreamKit Connect

These commands require a source build newer than v1.0.0.

StreamKit Connect suggests how a phone or encoder can reach your streaming PC: local PC, local network, direct internet connection, WireGuard VPN or an optional self-hosted relay. It checks real local addresses, ports and installed tools. Local checks cannot prove internet reachability. StreamKit never changes router, firewall or VPN settings.

## Use the dashboard

Save your setup and open **System → Connect**. Select **This PC**, **Same Wi-Fi** or **Mobile data**. The first card shows the suggested path and any remaining setup. A local address alone cannot confirm that a phone can reach the relay. The other four cards explain the alternatives.

The on-screen URLs hide the key. **Copy SRT URL** and **Copy RTMP URL** put the full secret on your clipboard for the encoder. Keep it out of screenshots, logs and support tickets. If no suitable address is known, the page explains what to check.

**Stream from → SRTLA backup** opens an offline [route planner](irl-pro.md#public-srtla-backup) for IRL Pro. Check phone upload, home download and OBS upload separately before choosing a relay. Only a public hostname can be copied here. Credentials stay with the encoder and receiver.

**Check public IP** sends a separate request to the server, which contacts api.ipify.org and falls back to ifconfig.me. Only use it if you want to share the server’s public IP with these services. Selecting another scenario or pressing **Recheck** returns to local checks. The [interactive demo](https://saftman.github.io/streamkit/demo/#connect) uses synthetic addresses and performs no lookup.

## Check the available modes

```bash
streamkit connect
streamkit connect --json
streamkit connect --scenario remote --probe-public-ip
```

Useful options:

- `--scenario auto|local|lan|remote` chooses which path is recommended. `remote` assumes the phone uses mobile data.
- `--probe-public-ip` is an explicit opt-in. StreamKit then contacts a public IP echo service (`api.ipify.org`, then `ifconfig.me`). The lookup does not send stream keys or setup data. Without this flag the public IP stays `not_checked`.
- `--public-host IP_OR_NAME` is the public IP or dynamic DNS name that reaches your router.
- `--vpn-host ADDRESS` is the address the phone reaches after the WireGuard app connects.
- `--relay-host NAME` is an optional self-hosted relay that you already operate.
- `--reveal` prints encoder URLs with the real stream key. Keep that output private. Without it, keys are masked.

The report shows:

- Local IPv4/IPv6 addresses (virtual adapters such as Hyper-V, WSL or Docker may appear).
- Optional public IP and whether it is in the carrier-grade NAT range `100.64.0.0/10`.
- Whether `mediamtx`, `ffmpeg` and `wg` are found on `PATH`.
- Whether the configured RTMP, SRT, API and metrics ports can be bound locally.
- Each mode with a status (`available`, `needs_setup`, `unavailable`) and a reason.
- Encoder URLs for the recommended mode. Remote modes never use `127.0.0.1` or `localhost`.

The same local-only report is available from the dashboard at `GET /api/connect` (for example `GET /api/connect?scenario=remote`). This endpoint performs no external network lookup.

## Modes and what they require

| Mode | Works when | Limit |
| --- | --- | --- |
| Local PC | Encoder or OBS runs on the same computer (`127.0.0.1`). | A phone on mobile data cannot use it. |
| Local network | Phone and PC are on the same Wi-Fi or LAN. | Guest Wi-Fi and router client isolation can block it. |
| Direct internet | Router forwards only the ingest ports (TCP RTMP, UDP SRT) to the PC and the firewall allows them. | Fails behind CGNAT or DS-Lite. Public IP changes need dynamic DNS. |
| Secure VPN | A WireGuard app on the phone connects to a reachable endpoint (PC with IPv6/forwarded WireGuard port, or a relay). | The streaming app cannot start the system VPN. Android and iOS need a VPN app and user permission. |
| Self-hosted relay | You run a small reachable relay (VPS or reachable home server). | Not included automatically; it is optional. |

StreamKit does not silently create router rules or firewall rules. The planned UPnP/NAT-PMP/PCP helper must ask for explicit approval and may only open the ingest ports. See the open issues in the StreamKit Remote Streaming milestone for planned work.

## Install and manage MediaMTX

StreamKit can download the official MediaMTX release, verify its SHA-256 checksum and manage the process:

```bash
streamkit setup
streamkit manage install
streamkit manage configure --out ~/.streamkit/mediamtx/mediamtx.yml
streamkit manage start --config ~/.streamkit/mediamtx/mediamtx.yml
streamkit manage status
streamkit manage stop
```

- `manage install` downloads from `github.com/bluenviron/mediamtx/releases` for Windows x64, Linux x64/arm64/armv7/armv6 or macOS x64/arm64. The archive is rejected if its SHA-256 does not match `checksums.sha256`. Pinned v1.23.0 hashes are built in.
- `manage configure` writes the relay YAML generated from your saved setup. Passwords and stream keys stay in that local file.
- `manage start` starts MediaMTX detached, writes a private PID file and waits until the loopback API answers. `manage status` and `manage stop` only handle the MediaMTX process recorded in that PID file; StreamKit compares the executable path and process start time before stopping it. If the relay crashed, verify that it has exited before moving the stale PID file.
- For a custom API port, pass `--api-port PORT` to `manage start`. Status reads the saved port automatically.
- Default data folder: `~/.streamkit/mediamtx` on every platform.

## Tested and not tested

Unit tests cover local port checks, public-IP response validation, CGNAT classification, mode evaluation, loopback rejection for remote URLs, `/api/connect`, checksum verification with local archives, archive traversal rejection and start/stop against a local fake API process. On Windows, the CLI also started, queried and stopped MediaMTX 1.23.0 from a checksum-verified archive on loopback with a custom API port. Real router port forwarding, real UPnP/NAT-PMP/PCP, dynamic DNS, WireGuard pairing, physical phones on mobile data and external relay hosts were not tested here.
