# Troubleshooting

This guide is a starting point when StreamKit, the dashboard or an ingest connection does not behave as expected. For detailed connection problems, also see the troubleshooting guide linked from the README under Guides.

## The command is not found

- If you installed from source, confirm that the package was installed into the Python environment you are using and that Python is 3.9 or newer.
- If you downloaded a standalone build, run it from the folder where you extracted it and check the file name for your platform.
- Run the version command from the README to confirm which build you are using.

## The dashboard does not open

- Check that the port is not already in use by another process. The README shows how to choose a different port.
- Keep the dashboard on `127.0.0.1` unless you understand the security notes in the README.
- Try a hard refresh if the page loads but looks stale after an update.

## OBS connection checks fail

- Confirm that obs-websocket 5 is enabled in OBS and that the host, port and password match.
- Note the exact error code reported by the probe. Connection refused, timeout and authentication errors point to different causes.
- Restart OBS after changing websocket settings, then run the check again.

## An ingest URL is rejected or a stream does not arrive

- Check the scheme and port. StreamKit parses `rtmp://`, `rtmps://`, `srt://` and `srtla://` URLs, and SRTLA needs a gateway that outputs plain SRT.
- Use the masking helper before sharing a URL, because parse output can include the stream key.
- Confirm that the relay or ingest server is running and that any firewall allows the port you configured.

## Windows or macOS warns about the download

The standalone builds are not code signed or notarised. Verify the file against `SHA256SUMS.txt` from the release assets before allowing it to run, as described in the README.

## Still stuck

Open a GitHub issue with your operating system, StreamKit version, how you installed it, the command you ran and the full error message. Mask stream keys, passwords and tokens before posting.
