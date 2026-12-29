# Remote streaming: home PC in Austria, phone on mobile data in Germany

This guide follows one common setup end to end: MediaMTX and OBS run on a
Windows home PC in Austria, while a phone on mobile data in Germany sends the
stream to it. StreamKit helps you choose a path and prepare the relay, but it
does **not** change router, firewall or VPN settings automatically.

## 0. Verified vs untested

StreamKit's unit tests cover local address/port checks, public-IP response
validation, CGNAT classification, loopback rejection in remote URLs, generated
relay configs and synthetic local RTMP/SRT relay streams. The Windows
MediaMTX lifecycle was also tested on loopback with a custom API port.

**Not tested by StreamKit:** real port forwarding on a home router, real
UPnP/NAT-PMP/PCP, dynamic DNS updates, WireGuard pairing or phone VPN clients,
a physical phone on a German mobile network reaching an Austrian home PC,
carrier CGNAT/DS-Lite behavior, and external relay hosts. Treat the steps below
as a checklist and verify each leg on your own network.

## 1. Choose a path

| Path | How it works | Limits |
| --- | --- | --- |
| Same Wi-Fi (LAN) | Phone and PC are on the same local network; use the PC's LAN IP | A phone on mobile data in Germany is not on the Austrian home LAN, so this is only for testing or local use |
| Direct internet | Router forwards only the ingest ports (TCP RTMP 1935, UDP SRT 8890) to the PC and Windows Firewall allows them | Fails behind carrier-grade NAT (CGNAT) or DS-Lite; home public IP may change (dynamic DNS needed) |
| WireGuard VPN | Phone connects to a reachable WireGuard endpoint (PC or a relay with forwarded/VPN port), then uses the VPN IP for the stream | Phone must run a VPN app; the streaming app cannot start the system VPN; the home PC still needs a reachable endpoint or IPv6/forwarding |
| Self-hosted relay / provider relay | A reachable server receives the phone stream; OBS pulls from it or the relay forwards to an ingest you control | Not included automatically; you operate the server (or use a third-party relay) and must secure it |

Run the local diagnostics first:

```sh
streamkit connect --scenario remote
```

The report lists local addresses, installed tools, port availability, optional
public IP and CGNAT status (`100.64.0.0/10`), and suggested encoder URLs for
the chosen path. Remote URLs never use `127.0.0.1` or `localhost`. Local checks
cannot prove that the internet can reach your PC. See
[StreamKit Connect](streamkit-connect.md) for all options and the dashboard
**System → Connect** page.

Optional flags:

```sh
# Explicit opt-in: contacts a public IP echo service (no stream keys are sent)
streamkit connect --scenario remote --probe-public-ip

# Supply your public IP/DDNS name, VPN address or relay host manually
streamkit connect --scenario remote --public-host home.example.com
streamkit connect --scenario remote --vpn-host 10.8.0.2
streamkit connect --scenario remote --relay-host relay.example.com
```

Do not paste `connect --reveal` output or real stream keys into issues, chat or
screenshots. Use masked URLs when asking for help.

## 2. Prepare MediaMTX and OBS on the Windows PC

1. Run `streamkit setup` (or the dashboard wizard) on the home PC. Choose a
   source (phone/SRT or RTMP), keep the generated ingest key private and save
   the generated relay config. See [First stream](first-stream.md) and
   [Windows home hosting](windows-home-hosting.md).
2. Install and start MediaMTX with the generated config:

   ```sh
   streamkit manage install
   streamkit manage configure --out mediamtx.yml
   streamkit manage start --config mediamtx.yml
   streamkit manage status
   ```

   `manage start` waits for the loopback API at `127.0.0.1:9997`. Keep that API
   and the metrics port on loopback; never forward TCP 9997 to the internet.
3. In OBS, add a Media Source using the **local read URL** from setup step 3,
   not the publish URL. Keep the platform stream key in OBS. The OBS setup is
   described in [OBS configuration](obs-configuration.md).
4. Get the full publish URL for the phone from setup step 3 or with
   `streamkit setup show` (use `--reveal` only in a private terminal). It looks
   like `srt://ADDRESS:8890?streamid=publish:STREAM_KEY&latency=150` or an RTMP
   URL such as `rtmp://ADDRESS:1935/live/STREAM_KEY`.

Do not use this PC's `127.0.0.1` address in the phone. Use a reachable address
for the selected path.

## 3. Allow ONLY the ingest ports where needed

Open only the ports your path needs and the same ports in any cloud security
group. StreamKit does not add these rules for you (planned firewall/dependency
checks are tracked separately and are not part of this guide).

### Windows Firewall on the home PC (direct or LAN access)

If Windows asks when MediaMTX starts, allow only the required network and keep
unrelated ports closed. For a private home network, the rules from
[Windows home hosting](windows-home-hosting.md#3-allow-the-ingest-ports-in-windows-firewall)
are:

```powershell
New-NetFirewallRule -DisplayName "StreamKit RTMP ingest" -Direction Inbound -Protocol TCP -LocalPort 1935 -Action Allow -Profile Private
New-NetFirewallRule -DisplayName "StreamKit SRT ingest" -Direction Inbound -Protocol UDP -LocalPort 8890 -Action Allow -Profile Private
```

If Windows classifies the home network as Public, do not expose MediaMTX to
the internet on that profile; change the network profile only if you trust the
network, or use a VPN/relay. Adjust ports if setup uses different ones.

### Router port forwarding (direct internet)

On the Austrian home router, create port-forwarding rules to the PC's reserved
LAN IP: TCP 1935 and/or UDP 8890 only (or your custom SRT/RTMP ports). Do not
forward the MediaMTX API or the dashboard port. If your home internet is
behind CGNAT/DS-Lite or your provider blocks inbound ports, port forwarding
will not work; use WireGuard via a reachable endpoint or a relay.

### VPS / relay

If you use a Linux VPS or relay, open only TCP 1935 and UDP 8890 (or your
custom ports) in `ufw`/firewall and the cloud provider's security group. See
[Linux VPS hosting](linux-vps-hosting.md#3-open-only-the-ingest-ports).

## 4. Option A: direct internet from the phone

Use this only when the home connection has a real public IP and you can
forward ports.

1. Check the router's WAN address and compare it with the public IP. If the
   WAN address is in `100.64.0.0/10` or differs from the public IP, you are
   likely behind CGNAT/Carrier NAT; direct inbound access will fail.
2. Forward TCP 1935 (RTMP) and/or UDP 8890 (SRT) on the router to the PC's LAN
   IP. Reserve that LAN IP in the router's DHCP table so the rule does not go
   stale.
3. If the public IP changes, use dynamic DNS and run
   `streamkit connect --scenario remote --public-host YOUR_DDNS_NAME`, or use
   the public IP directly for a one-off test. StreamKit does not update DNS.
4. Edit the phone encoder's SRT/RTMP settings with the public host/port and full
   publish URL from setup. For SRT use caller/push mode and the exact
   `streamid=publish:...` value. See [Smartphone encoder setup](smartphone-encoder.md).
5. Test with a low-bitrate, non-sensitive scene. If it fails, check the path
   below before changing more settings.

## 5. Option B: WireGuard VPN

WireGuard avoids exposing the streaming ports directly, but the phone still
must reach a WireGuard endpoint. A home PC behind CGNAT needs a reachable
endpoint (for example a VPS), IPv6, or a forwarded WireGuard UDP port on the
router. StreamKit does not yet create WireGuard keys, QR codes or revocation.

1. Set up WireGuard on the PC (or a VPS) and install the WireGuard app on the
   phone. Confirm the phone's mobile-data connection can reach the endpoint
   (allow its UDP port on the firewall/router).
2. Connect the phone to the VPN and test reachability with a ping or a local
   check if available. The streaming app cannot start the system VPN; the VPN
   must stay connected while streaming.
3. Use the PC's WireGuard address on the phone, for example:

   ```sh
   streamkit connect --scenario remote --vpn-host 10.8.0.2
   ```

4. Enter the resulting SRT/RTMP publish URL (with `10.8.0.2` or your VPN IP,
   not `127.0.0.1`) in the phone encoder. The relay's firewall must allow the
   ingest ports on the WireGuard interface; on Windows adjust the profile or
   rule scope carefully and do not disable the firewall.
5. If the phone switches between Wi-Fi and mobile data, verify that the VPN
   reconnects; if it does not, the stream will stall.

## 6. Option C: self-hosted relay or provider relay

A relay is useful when the home connection is behind CGNAT or you want the
phone to publish to a stable public host.

- **VPS you operate:** install MediaMTX with `streamkit manage` on a Linux VPS
  and open only TCP 1935/UDP 8890. Configure how OBS on the home PC receives
  the stream; the simple OBS Media Source read URL works when OBS can reach the
  relay. The `streamkit relay` generator can forward selected paths, but it
  does not create the VPS, DNS, TLS or a pull path for you.
- **Relay providers:** services can accept your phone SRT/SRTLA stream and
  provide a separate OBS read URL. They are optional, not bundled, and have
  their own limits and privacy terms. See [IRL Pro to OBS](irl-pro.md#public-srtla-backup)
  for notes on provider relays and SRTLA backup.
- **BELABOX:** BELABOX uses SRTLA to a separate SRTLA receiver/gateway before
  plain SRT reaches MediaMTX. See the
  [BELABOX and SRTLA gateway guide](encoders/belabox-srtla.md).

Never place provider or relay keys in StreamKit setup, screenshots or logs.
Use a separate ingest key and check who can access the relay.

## 7. Troubleshooting

| Symptom | Check |
| --- | --- |
| Works on same Wi-Fi, fails on mobile data | Expected for LAN mode; choose direct, WireGuard or relay. On direct mode check CGNAT, port forwarding, Windows Firewall and the public hostname |
| `connect` says CGNAT range `100.64.0.0/10` | Direct port forwarding normally cannot work; use WireGuard with a reachable endpoint or a relay |
| Timeout from outside, works on `127.0.0.1` | Router/firewall/cloud security group not forwarding TCP 1935 or UDP 8890, wrong LAN IP, or ISP blocks inbound ports |
| SRT fails while RTMP works | SRT needs UDP 8890 forwarded and allowed, not just TCP 1935 |
| Wrong key/path error | Copy the complete publish URL from setup again; keep `streamid=publish:...` and URL-encoding intact. Don't confuse the relay URL with a relay provider's URL |
| Works initially, stops later | Dynamic public IP changed (use DDNS), VPN dropped, weak mobile uplink, or MediaMTX stopped; check `streamkit manage status` and MediaMTX logs (keep logs private) |
| OBS shows nothing | OBS must use the **read** URL, not the publish URL; check **Stream Sources** / local path list reports `ready: true` while the phone publishes |

For more help, see [Troubleshooting](troubleshooting.md), [StreamKit Connect](streamkit-connect.md)
and [Smartphone encoder setup](smartphone-encoder.md). Keep stream keys,
ingest URLs, path names, screenshots and logs private when asking for help.
