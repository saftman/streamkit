# Security Policy

## Supported versions

StreamKit is a volunteer-maintained project. Security fixes are made on the current `main` branch and in the latest published release. See [Releases](https://github.com/saftman/streamkit/releases) for publicly available builds. Older releases are not supported. There is no guaranteed response time or security service-level agreement.

## Reporting a vulnerability

Please do **not** open a public issue for security problems.

Use GitHub's private vulnerability reporting:
<https://github.com/saftman/streamkit/security/advisories/new>

Include:

- what the problem is and which version or commit you tested,
- the operating system and how the dashboard is exposed (loopback, LAN, tunnel or public host),
- steps to reproduce it,
- what an attacker could do.

Do not include real stream keys, passwords, dashboard tokens or personal data. Use synthetic values and mask URLs like `streamkit mask` does.

You get an answer as soon as possible, usually within a week. If the report is valid, a fix and an advisory are published together. Please allow time for a fix before public disclosure.

## Security model and scope

StreamKit is a local-first toolkit, not a hardened multi-user server or a security boundary. Useful reports include bypassing dashboard authentication, leaking stored secrets or tokens, exposing a loopback-only service, executing untrusted input, or turning the dashboard into an unintended network listener.

### Network exposure and authentication

- `streamkit dashboard` and the desktop app listen on `127.0.0.1` by default. The desktop app always binds to loopback and has no authentication.
- Binding the CLI dashboard to a non-loopback host requires `STREAMKIT_DASHBOARD_TOKEN` (at least 16 characters). API and SSE requests accept `Authorization: Bearer <token>` or `X-Streamkit-Token`. Static assets remain readable so the UI can show its sign-in prompt. The server warns when it runs on a non-loopback host without TLS; optional `--tls-cert` and `--tls-key` enable HTTPS.
- The dashboard keeps the access token in browser session storage (`sessionStorage`), not local storage, and clears it when the browser session ends.
- State-changing API routes also require an `X-Streamkit-Action` header (for example `state:write`, `setup:write`, `alerts:write`, `servers:write`, `overlay:render` or `shutdown`). This is a request-forgery guard, not a replacement for authentication.
- The dashboard rejects unexpected HTTP hosts before routing. The bind host and local connection IP are accepted automatically. Add a specific external name with `--allowed-host` when a trusted proxy preserves that name. Use TLS or a trusted TLS tunnel for remote access.
- Every dashboard response sends `Content-Security-Policy`, `X-Frame-Options`, `X-Content-Type-Options: nosniff` and `Referrer-Policy: no-referrer`, and API responses are never cached. The dashboard policy allows only same-origin files and the known styles of generated overlays, and forbids framing. `connection-overlay.html` allows inline styles, because OBS adds a Browser Source's custom CSS that way, and can be framed only by the dashboard itself.
- The overlay connection page uses `GET /api/overlay/connection` with the `X-Streamkit-Action: overlay:status` header. Without `STREAMKIT_OVERLAY_TOKEN`, it requires dashboard authentication on a token-protected dashboard, or works on an unauthenticated loopback dashboard. Setting `STREAMKIT_OVERLAY_TOKEN` (at least 16 characters, different from the dashboard token) also accepts that token in `X-Streamkit-Overlay-Token` for this read-only endpoint only. Its response contains only status and bitrate. The Browser Source reads the token from the URL fragment and does not send it in the page request. Remove `STREAMKIT_OVERLAY_TOKEN` and restart to disable overlay access. Local loopback and standalone exported overlays keep working without remote access.

### Secrets and local data

- Stream keys and obs-websocket passwords are stored by the setup store in a private local file, `~/.streamkit/setup.json` by default (override with `--setup-path` or `--config`). The file is created with mode `0600` where the operating system supports it.
- Dashboard automation preferences and target selection are stored in `~/.streamkit/dashboard-state.json` by default (override with `--state-path`), also written privately. Alert, server-registry and analytics data stay in local files under the same directory.
- Sensitive setup values are masked in state snapshots, safe exports, public setup payloads and diagnostic reports. `POST /api/setup/reveal` requires the action header and returns full values only after an explicit request from an authenticated dashboard client; the UI keeps them in memory for the session.
- Generated `mediamtx.yml` files and relay specs can contain forward stream keys or passphrases. Keep them private and never commit them. `mask_ingest` is a best-effort helper for logs, not a security boundary; treat masked URLs as sensitive anyway.
- Stream keys typed into the dashboard are not stored in browser `localStorage`.

### Network behavior and dependencies

- Ingest parsing, masking, presets, relay config generation, scene collection generation, watchdog and reliability calculations are offline helpers.
- The only server StreamKit starts is the local dashboard server. It reads local files and serves the bundled UI/API. Optional OBS probing and setup verification connect only to the OBS or MediaMTX endpoints you configure. Local relay monitoring reads the MediaMTX API and metrics on loopback. StreamKit has no telemetry or cloud service and does not send stream data anywhere by itself.
- The runtime uses only the Python standard library. Optional test-only tools (Node for JavaScript checks, Playwright for the browser smoke job) are not part of the runtime or release binaries.
- Standalone builds for Windows and macOS are not code-signed or notarized yet. Verify downloads against `SHA256SUMS.txt` from the release before running them. Code signing is tracked in issue #30.
