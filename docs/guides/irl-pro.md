# IRL Pro to OBS

Use **Connect → Stream from → IRL Pro → OBS** in a source build newer than v1.0.0. [Try the demo](https://saftman.github.io/streamkit/demo/#connect) with synthetic addresses. The desktop dashboard stays on the PC. There is no need to publish your home IP, dashboard, OBS WebSocket or platform key.

## First connection

1. Use trusted Wi-Fi for the first test. On mobile data, connect both devices to a private VPN and use their VPN addresses. Limit access to the phone and PC and the configured SRT UDP port. Check any existing firewall and VPN policies. No router changes are made by StreamKit.
2. Save **First-run setup → Run on this computer → Smartphone → SRT**. Use an unpredictable ingest key unique to the relay. Keep the default relay listener. Pick the PC address reachable by the phone in Connect. Enter the phone’s own address in the adjacent field.
3. Download the private relay config. It allows one sender IP, denies remote reading, disables RTMP and disables publisher replacement. This restriction applies only when you run MediaMTX with that file. Keep it out of Git and cloud sync. Update it when addresses change. An IP allowlist is not device authentication or encryption. Use an authenticated VPN across untrusted networks.
4. Run the commands below from the folder with the downloaded file. Install once. Use the actual filename if the browser renamed it. For custom API ports pass `--api-port PORT` to start.

```sh
streamkit manage install
streamkit manage start --config mediamtx.yml
streamkit manage status
```

5. In [IRL Pro](https://irlpro.app/), add an SRT caller destination. Use the full publish URL, or enter the selected PC address, SRT port and copied stream ID separately. Start with H.264 and AAC. Turn off bonding for this direct connection. **Show private QR** encodes the URL locally. Use an offline scanner to copy the text if your version cannot import it. The QR clears after 45 seconds or on leaving the view. This does not revoke the key. If exposed, change the key, regenerate the YAML and update both devices.
6. Start sending from the phone. On the same computer, choose **Copy OBS input**. In OBS, add a **Media Source**, uncheck **Local File** and paste the read URL into **Input**. The address uses `127.0.0.1` and `streamid=read:…`. Never give this URL to the phone. Verify picture and audio before going live.
7. Set **OBS → Settings → Stream** to the destination of your choice. Enter the platform credentials only in OBS. Start or stop your broadcast there. Use `streamkit manage stop` when done.

For CLI setup, `streamkit manage configure --phone-ip PHONE_ADDRESS --out mediamtx.yml` generates the same restricted file. The general relay generator has different permissions. Do not expose it as a public backup.

## Public SRTLA backup

Open **Connect → Stream from → SRTLA backup** to plan a manual backup. StreamKit provides no public SRTLA receiver or automatic failover. The local QR uses plain SRT. Bonding works best with independent networks, such as mobile data and a hotspot on another carrier.

- **Keep OBS scenes.** OBS pulls the relay feed and broadcasts it. Your home ports stay closed and the platform key stays in OBS. You still need sustained upload. If necessary, run OBS on a trusted computer with a better connection.
- **Bypass weak home internet.** [Direct RTMPS forwarding](https://irl.com.de/guide/push-targets-multistream/) skips OBS and its overlays. [IRL.com.de stores your destination and platform key](https://irl.com.de/privacy-policy/) for this option. Never send to the same destination from both OBS and the relay.

### Free options reported by providers

| Provider | Access and limits |
| --- | --- |
| [IRL.com.de](https://irl.com.de/faq/) | Germany. [Twitch or Kick login](https://irl.com.de/terms-of-use/) and [email confirmation](https://changelog.irl.com.de/). Fair use without a fixed time limit. OBS playback or direct forwarding. Optional [BRB fallback](https://irl.com.de/guide/brb-fallback/) uses points for the whole time enabled. |
| [LOLS Cloud](https://irl.lols.gg/relays) | UK, Singapore and Australia. Twitch login and a read-only OBS link. [20 hours per person per month](https://irl.lols.gg/terms) across all keys. [Logs](https://irl.lols.gg/privacy) include IP, time and stream path for up to 30 days. |

Neither guarantees uptime. Operators see connection metadata and may access video. StreamKit has not verified either service or its transport encryption. Check both legs before sending sensitive content. A stream ID alone does not encrypt video.

### Test without going live

1. Stop OBS streaming. Disable forwarding and auto-start. Use your own provider account and a fresh publisher key. Share only the relay hostname and UDP port. Keep relay keys and full URLs out of StreamKit, screenshots and support posts.
2. Follow the [IRL.com.de](https://irl.com.de/guide/moblin-irl-pro/) or [LOLS](https://irl.lols.gg/relays) instructions for SRTLA in IRL Pro. Send a non-sensitive test scene at 720p, 2–4 Mbit/s, H.264 and AAC. Check relay statistics for a few minutes.
3. For OBS, add a second **Media Source**, uncheck **Local File** and paste the separate [read-only player URL](https://irl.com.de/guide/obs-as-player/). Check picture and sound while disconnecting and reconnecting one mobile link. Rehearse switching scenes manually.

[BELABOX Cloud](https://belabox.net/) also offers relays. Its [legacy receiver](https://github.com/BELABOX/srtla) is unsupported for production. [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) cannot directly relay UDP. A hostname pointing at your home router still reveals the home address. Never reuse primary credentials or forward a private LAN QR to a provider. The local phone profile rejects a relay arriving from a different IP. For shared hosting, require encryption or a private tunnel, isolate users, restrict admin access and test key revocation and takeover protection with two disposable accounts.

## Verification and privacy

Portable OBS 32.2.2 decoded changing video from an FFmpeg test publisher through MediaMTX 1.23.0 on Windows. The source and receiver were on the same PC. No external broadcast, audio, physical phone, VPN, native QR import or SRTLA bonding was tested. See [MediaMTX SRT publishing](https://mediamtx.org/docs/publish/srt-clients), [SRT reading](https://mediamtx.org/docs/read/srt) and [authentication](https://mediamtx.org/docs/features/authentication).

The dashboard, clipboard, private YAML, OBS scene collection and logs can contain addresses or ingest keys. Keep them out of screen capture. Setup exports omit private addresses, scene names and keys. Shared diagnostics retain verification outcomes without raw probe messages or disk paths. Review files before sharing.

## QR library

The local dashboard includes Project Nayuki’s [QR Code generator v1.8.0](https://github.com/nayuki/QR-Code-generator/blob/720f62bddb7226106071d4728c292cb1df519ceb/typescript-javascript/qrcodegen.ts), MIT license retained in [qrcodegen.js](../../streamkit/web/qrcodegen.js). Compiled with TypeScript 5.5.4 using `tsc qrcodegen.ts --target es2017 --outFile qrcodegen.js --newLine lf` with trailing whitespace removed. No remote script or QR service is used.
