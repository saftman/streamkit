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

A public relay hostname can be common to many streamers. Publishing rights must remain private. A hostname pointing at your home router still reveals the home address. An independent relay lets OBS initiate an outbound connection without opening the home network. The relay operator still sees connection metadata and may have access to video.

- Obtain a supported SRTLA receiver and a separate authenticated SRT playback endpoint. IRL Pro advertises bonding. [BELABOX Cloud](https://belabox.net/) offers hosted relays. Verify compatibility, pricing, encryption, quotas, data retention and revocation before using any provider. BELABOX marks the [legacy public receiver source](https://github.com/BELABOX/srtla) unsupported for production.
- Give each sender its own revocable publish credential. Require an independent, read-only credential for OBS. Never reuse the primary key or put credentials in the public hostname. Require encryption or a private tunnel, isolate tenants, restrict administrative ports and reject a second publisher replacing an active one. Verify with two disposable accounts before accepting guests.
- In IRL Pro use the receiver’s SRTLA host, UDP port and private publisher ID. In OBS create a second Media Source with its SRT **read** address. Preview it and switch manually. Provider formats vary. The direct StreamKit QR is plain SRT. The private phone profile rejects a relay arriving from a different IP.
- StreamKit provides no public SRTLA receiver, automatic failover or guarantee of path diversity. A second URL on the same connection cannot recover from losing that link. [Tailscale Funnel](https://tailscale.com/docs/features/tailscale-funnel) is TLS-only and cannot directly relay this UDP stream.

## Verification and privacy

Portable OBS 32.2.2 decoded changing video from an FFmpeg test publisher through MediaMTX 1.23.0 on Windows. The source and receiver were on the same PC. No external broadcast, audio, physical phone, VPN, native QR import or SRTLA bonding was tested. See [MediaMTX SRT publishing](https://mediamtx.org/docs/publish/srt-clients), [SRT reading](https://mediamtx.org/docs/read/srt) and [authentication](https://mediamtx.org/docs/features/authentication).

The dashboard, clipboard, private YAML, OBS scene collection and logs can contain addresses or ingest keys. Keep them out of screen capture. Setup exports omit private addresses, scene names and keys. Shared diagnostics retain verification outcomes without raw probe messages or disk paths. Review files before sharing.

## QR library

The local dashboard includes Project Nayuki’s [QR Code generator v1.8.0](https://github.com/nayuki/QR-Code-generator/blob/720f62bddb7226106071d4728c292cb1df519ceb/typescript-javascript/qrcodegen.ts), MIT license retained in [qrcodegen.js](../../streamkit/web/qrcodegen.js). Compiled with TypeScript 5.5.4 using `tsc qrcodegen.ts --target es2017 --outFile qrcodegen.js --newLine lf` with trailing whitespace removed. No remote script or QR service is used.
