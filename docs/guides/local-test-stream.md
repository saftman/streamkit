# Test a local stream with StreamKit

Use this test if you want to see measured relay bitrate before connecting a real encoder or streaming account. FFmpeg publishes a generated test pattern to MediaMTX on the same PC. StreamKit reads the relay API.

Install [StreamKit](https://github.com/saftman/streamkit/releases), [MediaMTX](https://github.com/bluenviron/mediamtx/releases) and [FFmpeg](https://ffmpeg.org/download.html) with the `libx264` encoder. Make a scratch folder and save this as `demo-setup.json`:

```json
{
  "deployment": "local",
  "source": "custom_rtmp",
  "listen_host": "127.0.0.1",
  "advertise_host": "127.0.0.1",
  "stream_key": "local-demo",
  "low_bitrate_kbps": 300
}
```

In the scratch folder, generate the config and start the relay:

```text
streamkit setup relay --config demo-setup.json --out demo-relay.yml
mediamtx demo-relay.yml
```

Use the full path to `mediamtx.exe` on Windows if it is outside your PATH. Open a second terminal in the same folder and start StreamKit with isolated files:

```text
streamkit dashboard --host 127.0.0.1 --port 8766 --setup-path demo-setup.json --registry-path demo-registry.json --alert-path demo-alerts.json --state-path demo-state.json
```

Open [the dashboard](http://127.0.0.1:8766/) and run this in a third terminal:

```text
ffmpeg -re -f lavfi -i testsrc2=size=480x270:rate=30 -an -c:v libx264 -preset ultrafast -tune zerolatency -b:v 600k -f flv rtmp://127.0.0.1:1935/local-demo
```

Wait a few seconds. **Overview** should show a live RTMP ingest and an incoming bitrate measured from MediaMTX. The exact bitrate varies. Stop FFmpeg with Ctrl+C and confirm the ingest goes offline. Stop the relay and dashboard with Ctrl+C in their terminals.

If a port is already in use, [check the existing listener](troubleshooting.md#dashboard-does-not-start-or-the-port-is-already-in-use) or give the demo its own ports. For an OBS follow-up, use [OBS configuration](obs-configuration.md) with the same loopback server and throwaway stream key.

Share your OS, versions, and whether StreamKit detected the stream and its disconnect. [Local test reports](https://github.com/saftman/streamkit/discussions/141)
