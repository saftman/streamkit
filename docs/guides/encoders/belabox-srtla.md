# BELABOX and SRTLA gateway guide

BELABOX publishes through **SRTLA** to an SRTLA receiver. The receiver combines
the links and outputs plain **SRT** to an ingest server. StreamKit's generated
MediaMTX relay accepts plain RTMP and SRT only: it does **not** terminate SRTLA
and does **not** include an SRTLA server or network bonding. `streamkit encoders
belabox` reports `relay_ingest: []` for the same reason.

```text
BELABOX encoder (Linux SBC, one or more modems)
        │  SRTLA over UDP (default port depends on receiver; often UDP 5000)
        ▼
SRTLA receiver / gateway (BELABOX srtla tools, BELABOX Cloud or compatible)
        │  plain SRT caller (UDP, usually 8890)
        ▼
StreamKit relay (MediaMTX) ──► OBS / local playback / configured forwarding
```

The receiver and StreamKit are two separate hops. Keep the SRTLA credentials
and the StreamKit ingest URL separate; they do not have to use the same
stream ID.

## 1. Prepare the StreamKit relay

1. Run `streamkit setup` (or the dashboard setup wizard) and choose SRT for the
   ingest. For a remote relay, follow [Linux VPS hosting](../linux-vps-hosting.md)
   or [Windows home hosting](../windows-home-hosting.md).
2. Copy the full SRT **publish** URL from setup step 3, or use
   `streamkit setup show` (add `--reveal` only in a private terminal). It looks
   like:

   ```text
   srt://YOUR_RELAY_HOST:8890?streamid=publish:YOUR_STREAM_KEY&latency=120
   ```

   The exact port, `streamid`, latency and optional passphrase come from your
   generated relay config. Keep the key and any passphrase private.
3. Start MediaMTX (`streamkit manage start --config mediamtx.yml`) or the
   configured service. The local API stays on `127.0.0.1:9997`; do not expose it
   to the internet.

## 2. Configure the SRTLA receiver

Configure the receiver/gateway according to its own documentation (for example
the BELABOX srtla tools or BELABOX Cloud). Two different settings are involved:

- **BELABOX → receiver:** SRTLA listener address and UDP port on the receiver,
  plus whatever stream ID or key the receiver expects. On the BELABOX side,
  enter the receiver's hostname/IP and port as the SRTLA destination.
- **Receiver → StreamKit:** the receiver's plain SRT **output** destination.
  Point it at the complete StreamKit `srt://` publish URL from step 1, with the
  relay's `streamid=publish:...` (URL-encode reserved characters if the
  receiver asks for an encoded stream ID) and caller/push mode. Do not point
  the receiver at `127.0.0.1` unless receiver and relay run on the same machine.

Some hosted receivers call the second hop "push target", "output URL" or
"custom SRT". The receiver is responsible for converting SRTLA input to plain
SRT output; the StreamKit relay only sees the final SRT connection.

## 3. Firewall and UDP notes

SRTLA and SRT both use UDP. Open only the ports each hop needs, and open the
same ports in any cloud security group or provider firewall.

| Hop | Port to allow | Where |
| --- | --- | --- |
| BELABOX → SRTLA receiver | The receiver's SRTLA UDP listener (BELABOX commonly uses UDP 5000; confirm with the receiver docs) | Receiver firewall and cloud security group |
| SRTLA receiver → StreamKit | StreamKit SRT ingest, UDP `8890` by default | Relay host firewall and, for a VPS, its cloud firewall |
| OBS / local tools → MediaMTX API | None external; keep TCP `9997` on loopback | Do not open the API port publicly |

Examples from the existing guides (adjust ports and network profiles; do not
disable the firewall):

```powershell
# Windows relay, private network profile only
New-NetFirewallRule -DisplayName "StreamKit SRT ingest" -Direction Inbound -Protocol UDP -LocalPort 8890 -Action Allow -Profile Private
```

```sh
# Ubuntu/Debian VPS with ufw
sudo ufw allow 8890/udp comment 'StreamKit SRT ingest'
```

If the SRTLA receiver runs on the same computer as MediaMTX, the receiver's
plain SRT output can use the relay's public hostname or `127.0.0.1`; no inbound
SRT port needs to be opened for that loopback hop, but the SRTLA receiver's
UDP port still needs to be reachable from BELABOX.

## 4. Verify safely

1. Start with a short, non-sensitive test pattern at 720p and a low bitrate
   (for example 2–4 Mbit/s).
2. On the relay computer, check the dashboard **Stream Sources** / path
   readiness or the relay's local path list. The configured path should report
   `ready: true` while the receiver is publishing.
3. The path list and MediaMTX logs can contain your stream key as a path name.
   Do not paste raw `/v3/paths/list` output, screenshots, logs or full URLs into
   issues or chat. Redact path names and hosts before sharing anything.
4. In OBS, add a Media Source using the local read URL from setup step 3 (not
   the publish URL) and confirm picture and audio.

## 5. Common failure modes

| Symptom | Likely cause | What to check |
| --- | --- | --- |
| BELABOX connects to the receiver, but MediaMTX never shows the path ready | Receiver output URL missing, wrong host/port, or receiver is not forwarding plain SRT | Check receiver status/logs, verify the receiver's SRT output points at the relay's SRT port and full `streamid=publish:...` URL |
| SRTLA sent directly to MediaMTX | MediaMTX has no SRTLA listener and cannot bond links | Put an SRTLA receiver in front; MediaMTX only accepts RTMP and plain SRT |
| Connection fails with "stream not found" or authentication errors | Wrong `streamid`, missing `publish:` prefix, wrong key/passphrase, or URL-encoding changed the ID | Copy the publish URL from setup again; keep the receiver's SRTLA ID separate from the relay stream ID |
| Timeout from BELABOX to the receiver | Receiver UDP port blocked, wrong address, or receiver bind address is loopback-only | Check receiver firewall/cloud security group and listen address for UDP |
| Receiver works locally, but not from BELABOX | Relay or receiver bound to `127.0.0.1`; firewall only allows the wrong profile/port | Use the reachable host/IP, allow UDP on the correct interface, check cloud firewall |
| Intermittent stalls with multiple modems | One uplink is weak; bonding does not make every link reliable | Check receiver link statistics; lower bitrate/latency; test with one modem if needed |

The receiver may also output RTMP if you configure it that way; StreamKit's
relay accepts RTMP on TCP `1935` too. This guide uses SRT because it is the
usual output for SRTLA receivers; check the receiver documentation before
changing protocols.

## Tested and not tested

- **Not tested in this repository with real hardware:** this guide was written
  from the documented BELABOX/SRTLA architecture and StreamKit's existing
  encoder profile and relay documentation. No BELABOX device, physical SRTLA
  receiver, mobile network bonding or live BELABOX Cloud account was used to
  verify these steps.
- **What is covered by StreamKit tests:** the encoder profile text, local
  MediaMTX RTMP/SRT configuration generation and local synthetic relay tests
  (see [Tested combinations](../tested-combinations.md) and
  [Linux VPS hosting](../linux-vps-hosting.md)). Those tests do not prove
  SRTLA receiver compatibility or internet reachability.
- Record what you actually tested (BELABOX version, receiver software/version,
  network and ports) when you adapt this guide for your setup.

## Sources

- <https://belabox.net/>
- <https://github.com/BELABOX/tutorial/wiki>
- <https://github.com/BELABOX/srtla>
- <https://mediamtx.org/docs/publish/srt>
