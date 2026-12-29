# Tested streaming combinations

Each result applies to the specific workflow and platform listed. A successful ingest test says nothing about mobile data coverage or remote access.

| Platform | Software | Interface | Verified behavior | Evidence |
| --- | --- | --- | --- | --- |
| Windows 10, build 19045 | FFmpeg 7.0.2 (libx264), MediaMTX 1.23.0 | RTMP, FLV | StreamKit detected a ready publisher, measured bitrate and detected the disconnect. | [Loopback test](#loopback-test) |
| Windows 10, build 19045 | FFmpeg 7.0.2 (libx264), MediaMTX 1.23.0 | SRT caller, MPEG-TS | StreamKit detected a ready publisher, measured bitrate and detected the disconnect. | [Loopback test](#loopback-test) |
| Windows | OBS Studio 32.2.2, obs-websocket 5.7.4 | Authenticated WebSocket on loopback | Discovered both scenes and the active scene. A wrong password failed and a retry succeeded. | [#130](https://github.com/saftman/streamkit/issues/130) |
| Windows 64-bit | OBS Studio 33.0.3 | Scene collection JSON, GDI+ text | Imported Live and BRB, rendered the text and retained both scenes after restart. | [#158](https://github.com/saftman/streamkit/pull/158) |
| Windows | OBS Studio 32.2.2, MediaMTX and FFmpeg | Browser Source on loopback | Observed low bitrate, signal loss and clearing after recovery. The report did not record relay or encoder versions. | [#168](https://github.com/saftman/streamkit/pull/168) |

## Loopback test

The [StreamKit backend at c0ce6c9](https://github.com/saftman/streamkit/commit/c0ce6c99de62bf3c4949ff0d1511802473e62999) monitored the MediaMTX v3 API every second. Both runs used synthetic H.264 video at 480 × 270, 30 fps and a 600 kbps target without audio. Only the local machine participated.

To reproduce, follow [Test a local stream](local-test-stream.md). Set the low bitrate threshold to 1400 kbps in the disposable setup file before starting. The recorded runs used ports 31835 (RTMP), 31836 (SRT), 31837 (API) and 31838 (metrics). The guide defaults work too. Use the RTMP command from the guide, stop it after 12 seconds and wait for the path to go offline. Then try SRT with the guide's default port, using an FFmpeg build with SRT support.

```text
ffmpeg -re -f lavfi -i testsrc2=size=480x270:rate=30 -an -c:v libx264 -preset ultrafast -tune zerolatency -b:v 600k -t 12 -f mpegts "srt://127.0.0.1:8890?streamid=publish:local-demo&latency=200000"
```

| Publisher | MediaMTX path while publishing | StreamKit sample at about 8 s | After stopping |
| --- | --- | --- | --- |
| RTMP | ready, `rtmpConn` | low, 604.5 kbps | not ready, offline |
| SRT | ready, `srtConn` | low, 621.4 kbps | not ready, offline |

Measured rates vary. Check the transition from a measured rate to offline, with no remaining bitrate.

## Awaiting device tests

[Moblin #95](https://github.com/saftman/streamkit/issues/95), [Larix Broadcaster #96](https://github.com/saftman/streamkit/issues/96) and [BELABOX with an SRTLA gateway #97](https://github.com/saftman/streamkit/issues/97) still need device-specific reports. Plain SRT on loopback does not verify a bonded SRTLA connection.
