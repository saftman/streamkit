# StreamKit Remote Streaming — issue backlog

Status: prepared on 2026-12-28. The GitHub token used for this session could read the repository and issues, but GitHub rejected milestone and issue creation (HTTP 403, "Resource not accessible by personal access token"). Create the milestone and issues below with a token that has Issues write access. No duplicate of the existing open issues was found (checked open issues #8–#242).

Milestone proposal: **StreamKit Remote Streaming** — free, self-hosted IRL streaming from a phone on mobile data through a home PC; safe dashboard startup, managed MediaMTX, StreamKit Connect diagnostics, WireGuard/relay remote access and a one-click mobile setup wizard.

Already implemented on branch `feat/streamkit-connect` (not yet merged): issues 1, 2 and 3 below. Keep them open until merged and verified on `main`.

## Delivery phases

| Phase | Scope | Backlog items below |
| --- | --- | --- |
| StreamKit 1.1 - Plug & Play | Automatic MediaMTX install, port conflicts, network detection, working OBS automation | 1, 2, 3, 7, live OBS automation (existing #8) |
| StreamKit 1.2 - Connect | Remote streaming, VPN, QR pairing, firewall setup, connection tests | 4, 5, 6, 8, 9, 10, 12 |
| StreamKit 1.3 - Reliability | SRTLA bonding, automatic reconnect, backup streams, reliable BRB scenes | existing reliability modules plus issue 13 QA and new reliability follow-ups |
| StreamKit 2.0 - Complete IRL Toolkit | Mobile control, complete monitoring, automatic updates, simplest setup | 12, 13 and long-term roadmap items |

Product positioning for all phases: **Your PC. Your Stream. Your Rules.** The free, open-source, self-hosted IRL streaming toolkit. No subscriptions. No mandatory cloud. No account required.

## P0 — issues implemented on the branch

### 1. Desktop: never bind or open another app's dashboard port (8765 conflict with OSSForge)
- **Labels:** bug, dashboard, testing
- **Problem:** On Windows `SO_REUSEADDR` allowed StreamKit to bind an owned port (for example OSSForge on 8765); the browser could open the other app. The browser also opened without confirming the page is StreamKit.
- **Acceptance criteria:** exclusive port check on Windows; 8765 preferred, then next free port, then ephemeral; `/api/health` has `service` and `instance_id`; browser opens only after matching identity; tests for busy port and foreign dashboard.
- **Plan:** `allow_reuse_address = os.name != "nt"`, instance ID in health, preflight `port_is_free`, background identity wait (`tests/test_desktop.py`).
- **Status:** implemented and tested on branch; needs review and merge.

### 2. StreamKit Connect: guided connection diagnostics and encoder URLs
- **Labels:** enhancement, integration, testing
- **Acceptance criteria:** CLI `streamkit connect` and `GET /api/connect`; detects local IPv4/IPv6, dependencies and local port availability; evaluates local/LAN/direct/VPN/relay modes; recommends one mode per scenario; remote encoder URLs never use localhost; stream keys masked unless `--reveal`; public IP check is opt-in.
- **Dependencies:** none.
- **Status:** implemented and tested on branch; needs review and merge.

### 3. Managed MediaMTX install and lifecycle
- **Labels:** enhancement, security, testing
- **Acceptance criteria:** `streamkit manage install|configure|start|stop|status`; official release download; SHA-256 verification before extraction; safe archive extraction; relay YAML from saved setup; PID file; start waits for loopback API; stop refuses foreign PIDs.
- **Dependencies:** none for local PC hosting.
- **Status:** implemented and tested on branch (with fake archives and fake API process); real client install on a clean Windows VM remains to verify.

## P1 — planned, not implemented yet

### 4. Connect: opt-in UPnP / NAT-PMP / PCP port forwarding with explicit approval
- **Labels:** enhancement, security, backend
- **Acceptance criteria:** detect gateway support (UPnP IGD, NAT-PMP, PCP); show the exact mapping (protocol, port, internal host) and require explicit user confirmation; open only RTMP TCP and SRT UDP ingest ports; refuse the dashboard/API/metrics ports; remove mappings on request; clear errors behind CGNAT; no third-party daemon required or documented fallback.
- **Dependencies:** #2.
- **Plan:** small stdlib UDP/HTTP client for SSDP/UPnP IGD, or document an optional gateway tool; tests with a fake gateway service.

### 5. Connect: dynamic DNS for changing public IPs
- **Labels:** enhancement, backend, documentation
- **Acceptance criteria:** explain and configure a DDNS provider without bundling credentials; detect public IP changes; show current advertised host and last change; support a user-owned update URL or manual provider instructions; never log update secrets.
- **Dependencies:** #2.

### 6. Connect: real remote connectivity test and actionable errors
- **Labels:** enhancement, testing, dashboard
- **Acceptance criteria:** test from outside the home network (for example using a phone on mobile data or an external probe endpoint); distinguish local reachability from internet reachability; explain firewall, port forwarding, CGNAT and wrong-host failures; never claim success from a loopback-only test.
- **Dependencies:** #2.

### 7. Firewall and dependency checks in first-run setup
- **Labels:** enhancement, testing, dashboard
- **Acceptance criteria:** detect missing MediaMTX/FFmpeg, occupied ingest ports and likely Windows Firewall blocks; offer a copyable, least-privilege firewall command for private networks and ingest ports only; show results in setup/diagnostics.
- **Dependencies:** #3.

### 8. VPN: WireGuard per-device pairing, QR codes and revocation
- **Labels:** enhancement, security, integration
- **Acceptance criteria:** research note comparing WireGuard, peer-to-peer NAT traversal and existing open-source implementations; generate individual client keys with the official `wg` tool (do not reimplement cryptography); downloadable per-device config plus QR code; Android/iOS client instructions; revoke a single device; explain that mobile streaming apps cannot start a system VPN; state clearly that a home PC behind CGNAT still needs IPv6, a reachable endpoint or a relay.
- **Dependencies:** #2, #6.
- **Notes:** the `wg` tool is currently only detected by StreamKit Connect.

### 9. Mobile companion app investigation and deep links
- **Labels:** documentation, enhancement, integration
- **Acceptance criteria:** evaluate whether a small companion app simplifies VPN pairing and stream setup compared with existing apps (Moblin, Larix); document `moblin://` / QR import behavior with a real device test; do not claim a streaming URL can start a VPN.
- **Dependencies:** #8, existing #95 and #96 (encoder guides).

### 10. One-click mobile setup wizard with QR code
- **Labels:** enhancement, dashboard, frontend, design
- **Acceptance criteria:** guided flow: install, start server, choose local/remote, detect best mode, scan QR code with phone, import VPN config when required, copy/open the compatible SRT/RTMP URL, start streaming. QR code generation in stdlib or documented dependency; never shows localhost as remote encoder address; real connectivity test integrated; actionable errors.
- **Dependencies:** #2, #6, #8.

### 11. Remote streaming guide: home PC in Austria, phone on mobile data in Germany
- **Labels:** documentation, help wanted
- **Acceptance criteria:** step-by-step guide with Windows home PC, phone on mobile data, MediaMTX, OBS, LAN vs direct vs WireGuard vs relay, CGNAT limits, firewall commands, dynamic IP and troubleshooting. Clearly separates verified tests from untested paths.
- **Dependencies:** #2, #4, #8.

### 12. Dashboard: StreamKit Connect page
- **Labels:** enhancement, dashboard, frontend, design
- **Acceptance criteria:** show `/api/connect` results, mode cards with honest status/reason, copy buttons for the recommended SRT/RTMP URL (masked by default), external IP probe only after explicit click, accessible at phone width.
- **Dependencies:** #2, #10.

### 13. Release QA for remote streaming on clean Windows
- **Labels:** testing, github_actions
- **Acceptance criteria:** clean Windows install from the release archive; port 8765 occupied by another app; managed MediaMTX install; LAN streaming; remote streaming from a different network; VPN pairing; CGNAT failure message; network interruption; invalid credentials; packaged desktop no longer requires Python. Record tested revision, environment and remaining limits.
- **Dependencies:** #1, #2, #3, #6.

## Suggested commands

Create the milestone in the GitHub web UI or with a token that has Issues/Administration write access. Then create each issue from this file, for example:

```bash
gh issue create -R saftman/streamkit \
  --title "Desktop: never bind or open another app's dashboard port (8765 conflict with OSSForge)" \
  --label bug --label dashboard --label testing \
  --body-file issue-01.md
```
