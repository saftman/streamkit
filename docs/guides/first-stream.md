# First IRL stream

This guide walks through a first stream with StreamKit, MediaMTX and your encoder. StreamKit does not bundle MediaMTX or an encoder. You install them separately.

The setup wizard, configuration validation, relay YAML generation and secret redaction are tested by the StreamKit test suite. Physical phones, hardware encoders and OBS scene switching were not tested on real hardware for this guide. Steps that need your own device are marked.

To try measured monitoring with just this PC and synthetic video, follow [Test a local stream](local-test-stream.md). See [tested streaming combinations](tested-combinations.md) for the exact versions and checks.

## 1. Install StreamKit and MediaMTX

- StreamKit: download the release for your platform or install from source (Python 3.9+). See the main README.
- MediaMTX: download a release from the MediaMTX project (https://github.com/bluenviron/mediamtx/releases) for the computer or server that will run the relay.
- Optional: FFmpeg on the relay computer for a synthetic test stream.

## 2. Run the setup wizard

Start the dashboard:

```bash
streamkit dashboard
```

Open `http://127.0.0.1:8765/` and choose **Setup**. The wizard has six steps:

1. **Deployment**: where MediaMTX runs.
2. **Source**: smartphone, hardware encoder, OBS, custom SRT or custom RTMP.
3. **Ingest**: server address, ports, stream key, protocol and connection details.
4. **OBS**: WebSocket address, password, connection test and scene discovery.
5. **Automation**: live, BRB, connection lost and reconnecting scenes, low bitrate threshold and recovery delay.
6. **Verify**: configuration, server, ingest and OBS checks plus test stream instructions.

The same wizard is available in a terminal:

```bash
streamkit setup
```

Use **Save & next** to save progress. Settings stay editable by returning to any step. Stream keys and OBS passwords are masked in the browser and never appear in diagnostic reports.

The setup file is stored at `~/.streamkit/setup.json` by default with private file permissions where supported. You can choose another path with `--config` or `streamkit dashboard --setup-path PATH`.

## 3. Generate and start MediaMTX

From the Verify step of the wizard, use **Download MediaMTX config** and save it as `mediamtx.yml` next to the MediaMTX binary. Or run:

```bash
streamkit setup relay --out mediamtx.yml
```

`mediamtx.yml` contains your stream keys. Keep it private and do not commit or share it.

Start MediaMTX on the relay computer:

```bash
# Linux or macOS
./mediamtx mediamtx.yml

# Windows
mediamtx.exe mediamtx.yml
```

The generated config listens for RTMP on port 1935 and SRT on port 8890, and keeps the MediaMTX API and metrics on `127.0.0.1` only. Unused RTSP, HLS, WebRTC, MoQ and playback listeners are disabled.

## 4. Connect the encoder

Use the copy buttons in step 3 of the wizard. The key is revealed only for that action and is copied to your clipboard.

- **OBS or RTMP encoder**: server `rtmp://ADDRESS:1935/`, stream key from **OBS stream key**. See [OBS configuration](obs-configuration.md).
- **Phone or SRT encoder**: use the full `srt://ADDRESS:8890?streamid=publish:STREAM_KEY&latency=120` URL. See [Smartphone encoder setup](smartphone-encoder.md).
- **Hardware encoder**: use RTMP or SRT if the device supports it. Check its manual first.

Use an address the encoder can reach. Enter `127.0.0.1` for an encoder on the relay computer and the relay's LAN IP for a phone on the same Wi-Fi. Over mobile data, enter the relay's private VPN address if the phone is on the same VPN, or the public address of your VPS relay. The StreamKit dashboard keeps its own local address. See [Smartphone encoder setup](smartphone-encoder.md#1-get-the-ingest-details) for the network choices.

## 5. Verify and test

In the wizard Verify step, choose **Run setup verification**. It checks:

- configuration validation
- server availability (MediaMTX API; local deployments only)
- ingest connectivity (RTMP TCP port, or SRT host resolution)
- OBS connectivity and scene discovery (when OBS is configured)

A failed check shows troubleshooting steps. Verification is saved as complete only when every required check passes. On the terminal:

```bash
streamkit setup verify
```

Then start a short test stream from the encoder and follow the **Test stream instructions** shown after verification. For RTMP, open the local MediaMTX API on the relay computer:

```text
http://127.0.0.1:9997/v3/paths/list
```

The configured path should show `ready: true` while the encoder is publishing.

## 6. Keep your setup private

- Use **Download diagnostic report** for help requests. Stream keys and OBS passwords are removed.
- Use **Export safe configuration** to save non-secret settings.
- Never share `mediamtx.yml`, `streamkit setup show --reveal` output or screenshots that show a stream key.
- For connection problems, see [Troubleshooting](troubleshooting.md).

Automatic OBS scene switching is not sent by this wizard. The wizard saves the scene mapping for the reliability engine. After the explicit opt-in in setup step 4, discovered OBS scenes can be switched manually; automatic scene output remains separate work.
