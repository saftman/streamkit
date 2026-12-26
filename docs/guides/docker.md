# Docker installation

## Status

StreamKit does **not** currently ship an official Docker image, Dockerfile or Compose file. The onboarding work was done on a computer without Docker, so no container procedure was executed or tested. Do not assume a container recipe below is supported or complete.

Use a native installation (release binary or Python 3.9+ from source) for tested StreamKit behavior:

- [First IRL stream](first-stream.md)
- [Windows home hosting](windows-home-hosting.md)
- [Linux VPS hosting](linux-vps-hosting.md)

## What works today in containers

StreamKit is a pure Python package with no runtime dependencies. Its CLI commands only need a Python 3.9+ environment and a mounted volume for the setup file and generated config. That makes container packaging possible, but **MediaMTX is a separate program** and needs its own ports and UDP handling for SRT.

Requirements a future official container setup must meet:

- Expose RTMP TCP 1935 and SRT UDP 8890 for MediaMTX.
- Keep the StreamKit dashboard and MediaMTX API/metrics on private interfaces or a local-only mapping. They have no remote authentication.
- Store `setup.json` and `mediamtx.yml` on a private volume, not inside the image.
- Be tested with real Docker on Linux and Windows before it is documented as supported.

## If you want to help

Container packaging and an example Compose setup are open for contributors. A pull request should include the Dockerfile or Compose file, a volume layout, port mapping that keeps the dashboard/API private, and commands that were actually run on a machine with Docker. Do not claim SRT/UDP support without testing it.

In the meantime, generate a MediaMTX config on the host with StreamKit and run MediaMTX directly as described in [Linux VPS hosting](linux-vps-hosting.md) or [Windows home hosting](windows-home-hosting.md).

## Why there is no untested recipe here

Stream keys are stored in `mediamtx.yml` and the setup file, and SRT needs UDP port mapping. An untested Compose file could leak the dashboard or break SRT in ways that are hard to debug for a first-time streamer. The honest answer for this release is: install natively until a tested container package exists.
