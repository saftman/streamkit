"""Command line interface for streamkit."""

from __future__ import annotations

import argparse
import getpass
import json
import math
import os
import queue
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import __version__
from .encoders import VERIFIED_ON, get_encoder_profile, list_encoder_profiles, profiles_for_ingest
from .ingest import mask_ingest, parse_ingest
from .mediamtx import (
    DEFAULT_MEDIAMTX_URL,
    DEFAULT_TIMEOUT_S,
    MediaMTXClient,
    format_mediamtx_summary,
)
from .mediamtx_manager import (
    MEDIAMTX_VERSION,
    MediaMTXManagerError,
    configure_mediamtx,
    install_mediamtx,
    mediamtx_status,
    start_mediamtx,
    stop_mediamtx,
)
from .obs import brb_scene_collection
from .portable_obs import (
    DEFAULT_DASHBOARD_URL,
    OBS_PORTABLE_SHA256,
    OBS_PORTABLE_ZIP_URL,
    PortableObsError,
    launch_portable_obs,
    prepare_portable_obs,
)
from .overlays import BACKGROUNDS, OVERLAYS, render_overlay
from .presets import (
    PORTRAIT_PRESETS,
    PRESETS,
    SQUARE_PRESETS,
    check_ceiling,
    load_profiles,
    preset_catalog_entry,
    recommend_portrait_preset,
    recommend_preset,
    recommend_square_preset,
)
from .config import (
    ENV_PRESETS_MAX,
    ENV_RECORDINGS_TEMPLATE,
    ENV_WATCHDOG_DROP,
    ENV_WATCHDOG_RECOVER,
    load_config,
    resolve_config_path,
    resolve_setting,
)
from .plugins import discover_plugins, format_plugin_table
from .recordings import (
    DEFAULT_TEMPLATE as DEFAULT_RECORDINGS_TEMPLATE,
    format_recordings_plan,
    organize_recordings,
)
from .relay_config import load_relay_spec, relay_summary, write_mediamtx_config
from .setup import (
    DEPLOYMENTS,
    PROTOCOLS,
    SOURCES,
    STEP_KEYS,
    SetupConfig,
    SetupStore,
    apply_setup_update,
    build_diagnostic_report,
    deployment_instructions,
    ingest_endpoints,
    public_setup_payload,
    test_stream_instructions,
    verify_setup,
    write_setup_relay,
)
from .watchdog import (
    HeartbeatSample,
    StreamWatchdog,
    WatchEvent,
    WatchRunSummary,
    parse_jsonl_heartbeat,
)

_OK_VALUES = {"ok", "1", "true"}
_FAIL_VALUES = {"fail", "0", "false"}


def _parse_heartbeat_line(line: str, lineno: int) -> Tuple[float, bool]:
    parts = line.split()
    if len(parts) != 2:
        raise ValueError(f"line {lineno}: expected '<unix_seconds> <ok|fail>', got {line!r}")
    try:
        timestamp = float(parts[0])
    except ValueError:
        raise ValueError(f"line {lineno}: invalid timestamp {parts[0]!r}") from None
    if not math.isfinite(timestamp):
        raise ValueError(f"line {lineno}: invalid timestamp {parts[0]!r}")
    status = parts[1].lower()
    if status in _OK_VALUES:
        return timestamp, True
    if status in _FAIL_VALUES:
        return timestamp, False
    raise ValueError(f"line {lineno}: invalid status {parts[1]!r}")


def _emit_watchdog_action(
    action: str,
    sample: HeartbeatSample | None,
    events: Optional[List[WatchEvent]],
    *,
    flush: bool = False,
) -> None:
    if events is not None:
        events.append(
            WatchEvent(
                action=action,
                timestamp=None if sample is None else sample.timestamp,
                line=None if sample is None else sample.line,
                label=None if sample is None else sample.label,
                source=None if sample is None else sample.source,
            )
        )
    else:
        print(action, flush=flush)


def _update_watchdog(
    dog: StreamWatchdog,
    line: str,
    lineno: int,
    *,
    arrival_time: float | None = None,
    events: Optional[List[WatchEvent]] = None,
    summary: Optional[WatchRunSummary] = None,
) -> None:
    stripped = line.strip()
    if not stripped:
        return
    timestamp, ok = _parse_heartbeat_line(stripped, lineno)
    sample = HeartbeatSample(timestamp=timestamp, ok=ok, line=lineno)
    action = dog.update(timestamp, ok, arrival_time=arrival_time)
    if summary is not None:
        summary.add(sample)
    if action is not None:
        _emit_watchdog_action(action, sample, events, flush=arrival_time is not None)


def _watchdog_with_silence(
    dog: StreamWatchdog,
    events: Optional[List[WatchEvent]] = None,
    summary: Optional[WatchRunSummary] = None,
) -> None:
    messages = queue.Queue()
    next_line = threading.Event()
    stopped = threading.Event()
    stdin = sys.stdin

    def read_lines() -> None:
        try:
            for line in stdin:
                messages.put(line)
                # Let the caller validate the line before starting another read.
                next_line.wait()
                next_line.clear()
                if stopped.is_set():
                    return
        except (ValueError, OSError) as exc:
            messages.put(exc)
        else:
            messages.put(None)

    threading.Thread(target=read_lines, daemon=True).start()
    lineno = 0
    try:
        while True:
            deadline = dog.silence_deadline
            timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
            if timeout is not None:
                timeout = min(timeout, threading.TIMEOUT_MAX)
            try:
                line = messages.get(timeout=timeout)
            except queue.Empty:
                line = ""
            # Sample both deadlines and arrivals on the consumer thread. A
            # producer preempted before put() cannot rewind this clock.
            arrival_time = time.monotonic()
            if line is None:
                return
            if isinstance(line, Exception):
                raise line
            action = dog.check_silence(arrival_time)
            if action is not None:
                _emit_watchdog_action(action, None, events, flush=True)
            if line:
                lineno += 1
                _update_watchdog(
                    dog,
                    line,
                    lineno,
                    arrival_time=arrival_time,
                    events=events,
                    summary=summary,
                )
                next_line.set()
    finally:
        stopped.set()
        next_line.set()


def _watchdog_jsonl_lines(
    dog: StreamWatchdog,
    lines,
    events: Optional[List[WatchEvent]],
    summary: WatchRunSummary,
) -> None:
    previous_timestamp: Optional[float] = None
    for lineno, raw_line in enumerate(lines, start=1):
        sample = parse_jsonl_heartbeat(raw_line, lineno)
        if sample is None:
            continue
        if previous_timestamp is not None and sample.timestamp < previous_timestamp:
            raise ValueError(f"line {lineno}: timestamps must not go backwards")
        try:
            action = dog.update(sample.timestamp, sample.ok)
        except ValueError as exc:
            raise ValueError(f"line {lineno}: {exc}") from None
        previous_timestamp = sample.timestamp
        summary.add(sample)
        if action is not None:
            _emit_watchdog_action(action, sample, events)


def _run_watchdog_heartbeats_file(
    dog: StreamWatchdog,
    path: str,
    events: Optional[List[WatchEvent]],
    summary: WatchRunSummary,
) -> None:
    if path == "-":
        _watchdog_jsonl_lines(dog, sys.stdin, events, summary)
        return
    heartbeats_path = Path(path)
    if not heartbeats_path.exists():
        raise ValueError(f"heartbeat file not found: {heartbeats_path}")
    if not heartbeats_path.is_file():
        raise ValueError(f"heartbeats path is not a file: {heartbeats_path}")
    try:
        handle = heartbeats_path.open("r", encoding="utf-8")
    except OSError as exc:
        raise ValueError(
            f"cannot read heartbeat file {heartbeats_path}: {exc.strerror or 'read error'}"
        ) from None
    with handle:
        try:
            _watchdog_jsonl_lines(dog, handle, events, summary)
        except UnicodeDecodeError:
            raise ValueError("heartbeat file is not valid UTF-8") from None
        except OSError as exc:
            raise ValueError(
                f"cannot read heartbeat file {heartbeats_path}: {exc.strerror or 'read error'}"
            ) from None


def _print_watchdog_json(events: List[WatchEvent], summary: WatchRunSummary) -> None:
    print(json.dumps({"events": [event.to_dict() for event in events], "summary": summary.to_dict()}, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="streamkit", description="Offline helpers for IRL streaming and OBS")
    parser.add_argument("--version", action="version", version=f"streamkit {__version__}")
    parser.add_argument(
        "--config",
        dest="tool_config",
        default=None,
        metavar="PATH",
        help="path to the non-secret tool config JSON file (overrides STREAMKIT_CONFIG)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_parse = sub.add_parser("parse", help="validate an ingest URL and print its parts")
    p_parse.add_argument("url", nargs="?")
    p_parse.add_argument("--mask", action="store_true", help="mask the stream key or streamid in JSON")
    p_parse.add_argument("--batch", metavar="FILE", help="read one URL per line from FILE (or - for stdin) and print JSON Lines; secrets are masked")

    p_mask = sub.add_parser("mask", help="mask the stream key or passphrase in an ingest URL")
    p_mask.add_argument("url", nargs="?")
    p_mask.add_argument("--batch", metavar="FILE", help="read one URL per line from FILE (or - for stdin) and print JSON Lines")

    p_diagnose = sub.add_parser("diagnose", help="check the local installation without reading setup")
    p_diagnose.add_argument("--json", action="store_true", help="write a machine-readable report")

    p_connect = sub.add_parser("connect", help="detect usable local, LAN, remote, VPN and relay connection modes")
    p_connect.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_connect.add_argument("--json", action="store_true", help="write a machine-readable report")
    p_connect.add_argument(
        "--probe-public-ip",
        action="store_true",
        help="opt-in: look up the public IP through an IP echo service",
    )
    p_connect.add_argument("--public-host", default=None, help="public IP or dynamic DNS name that reaches this computer")
    p_connect.add_argument("--vpn-host", default=None, help="address the phone reaches after connecting WireGuard")
    p_connect.add_argument("--relay-host", default=None, help="optional self-hosted relay host name or IP")
    p_connect.add_argument(
        "--scenario",
        choices=("auto", "local", "lan", "remote"),
        default="auto",
        help="choose which connection path to recommend",
    )
    p_connect.add_argument(
        "--reveal",
        action="store_true",
        help="include the real stream key in encoder URLs (keep the output private)",
    )

    p_manage = sub.add_parser("manage", help="install, configure and manage a local MediaMTX relay")
    manage_sub = p_manage.add_subparsers(dest="manage_command", required=True)
    p_m_install = manage_sub.add_parser("install", help="download, verify and extract MediaMTX")
    p_m_install.add_argument("--dir", default=None, help="install directory (default: ~/.streamkit/mediamtx)")
    p_m_install.add_argument("--version", default=MEDIAMTX_VERSION)
    p_m_install.add_argument("--force", action="store_true", help="replace an existing installation")
    p_m_configure = manage_sub.add_parser("configure", help="write the MediaMTX relay config from saved setup")
    p_m_configure.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_m_configure.add_argument("--out", required=True, help="path for the generated MediaMTX YAML")
    p_m_configure.add_argument("--phone-ip", help="restrict SRT publishing to one private phone IP and reading to local OBS")
    p_m_configure.add_argument("--force", action="store_true", help="overwrite --out if it exists")
    p_m_start = manage_sub.add_parser("start", help="start MediaMTX in the background")
    p_m_start.add_argument("--binary", default=None, help="path to the mediamtx binary (default: managed install folder)")
    p_m_start.add_argument("--config", required=True, help="path to the generated MediaMTX YAML")
    p_m_start.add_argument("--pid-file", default=None, help="PID file (default: ~/.streamkit/mediamtx/mediamtx.pid)")
    p_m_start.add_argument("--log-file", default=None, help="log file (default: ~/.streamkit/mediamtx/mediamtx.log)")
    p_m_start.add_argument("--api-port", type=int, default=9997)
    p_m_start.add_argument("--timeout", type=float, default=8.0, help="seconds to wait for the local API")
    p_m_stop = manage_sub.add_parser("stop", help="stop the managed MediaMTX process")
    p_m_stop.add_argument("--pid-file", default=None)
    p_m_status = manage_sub.add_parser("status", help="show whether managed MediaMTX is running")
    p_m_status.add_argument("--pid-file", default=None)
    p_m_status.add_argument("--api-port", type=int, help="override the recorded API port")

    p_overlay = sub.add_parser("overlay", help="generate an offline OBS Browser Source overlay")
    p_overlay.add_argument("kind", choices=OVERLAYS)
    p_overlay.add_argument("--text", help="custom headline")
    p_overlay.add_argument("--background", choices=BACKGROUNDS, help="defaults to transparent for lowbitrate, dark otherwise")
    p_overlay.add_argument("--out", type=Path, help="write HTML to a file instead of stdout")

    p_presets = sub.add_parser(
        "presets",
        help="recommend bitrate settings for a resolution and fps",
        description="Suggest bitrate targets for a resolution and fps. Presets are general encoder targets, not platform guarantees.",
    )
    p_presets.add_argument("height", type=int, nargs="?")
    p_presets.add_argument("fps", type=int, nargs="?")
    p_presets.add_argument(
        "--profiles",
        metavar="FILE",
        help="list built-in presets and custom presets from a local JSON profiles file",
    )
    p_presets.add_argument("--max-kbps", type=int, default=None, help="ceiling in kbps (default: config or no ceiling)")
    orientation = p_presets.add_mutually_exclusive_group()
    orientation.add_argument("--portrait", action="store_true", help="recommend a vertical (portrait) preset")
    orientation.add_argument("--square", action="store_true", help="recommend a square 1080 x 1080 preset")

    p_brb = sub.add_parser("brb", help="generate a minimal OBS scene collection with a BRB scene")
    p_brb.add_argument("--text", default="Be right back")
    p_brb.add_argument("--image", default=None, help="path to an image shown in the BRB scene")
    p_brb.add_argument(
        "--text-source",
        choices=("text_gdiplus_v2", "text_ft2_source_v2"),
        default="text_gdiplus_v2",
        help="OBS text source ID (text_gdiplus_v2 on Windows, text_ft2_source_v2 on Linux/macOS)",
    )
    p_brb.add_argument("--out", default=None, help="write JSON to this file instead of stdout")

    p_dash = sub.add_parser("dashboard", help="serve the local web dashboard")
    p_dash.add_argument("--host", default="127.0.0.1")
    p_dash.add_argument("--allowed-host", action="append", default=[], metavar="HOST",
                        help="accept an additional browser-facing host name or IP (repeatable, without port)")
    p_dash.add_argument("--port", type=int, default=8765)
    p_dash.add_argument("--setup-path", default=None, help="path to local setup config JSON file")
    p_dash.add_argument("--registry-path", default=None, help="path to local server registry JSON file")
    p_dash.add_argument("--alert-path", default=None, help="path to local alert store JSON file")
    p_dash.add_argument("--state-path", default=None, help="path to local dashboard state JSON file")
    p_dash.add_argument("--tls-cert", default=None, help="TLS certificate PEM file for HTTPS")
    p_dash.add_argument("--tls-key", default=None, help="TLS private key PEM file for HTTPS")

    p_watchdog = sub.add_parser("watchdog", help="read heartbeat lines from stdin and print BRB actions")
    p_watchdog.add_argument("--drop-after", type=float, default=None, help="seconds down before show_brb (default: config or 5)")
    p_watchdog.add_argument("--recover-after", type=float, default=None, help="seconds healthy before hide_brb (default: config or 3)")
    p_watchdog.add_argument("--silence-timeout", type=float, metavar="SECONDS",
                            help="show BRB when an open heartbeat stream falls silent after a heartbeat (live text input only)")
    p_watchdog.add_argument(
        "--heartbeats",
        metavar="FILE",
        help="replay JSON Lines heartbeats from FILE (or - for stdin) using recorded timestamps",
    )
    p_watchdog.add_argument("--json", action="store_true", help="write events and a run summary as JSON instead of action lines")

    p_plugins = sub.add_parser("plugins", help="list locally installed plugins")
    plugins_sub = p_plugins.add_subparsers(dest="plugins_command", required=True)
    p_plugins_list = plugins_sub.add_parser("list", help="discover local plugins and show their status")
    p_plugins_list.add_argument(
        "--dir",
        default=None,
        help="plugin directory (default: STREAMKIT_PLUGINS_DIR or ~/.streamkit/plugins)",
    )
    p_plugins_list.add_argument("--json", action="store_true", help="print machine-readable JSON")

    p_config = sub.add_parser("config", help="inspect and validate the non-secret CLI tool config")
    config_sub = p_config.add_subparsers(dest="config_command", required=True)
    for config_command, config_help in (
        ("path", "print the resolved config file path"),
        ("show", "show the resolved config path and effective safe values"),
        ("validate", "validate the config file and report errors"),
    ):
        p_config_cmd = config_sub.add_parser(config_command, help=config_help)
        p_config_cmd.add_argument("--config", dest="sub_config", default=None, metavar="PATH", help="config file path")
        p_config_cmd.add_argument("--json", action="store_true", help="print machine-readable JSON")

    p_recordings = sub.add_parser("recordings", help="organize local recording files")
    recordings_sub = p_recordings.add_subparsers(dest="recordings_command", required=True)
    p_rec_org = recordings_sub.add_parser(
        "organize",
        help="plan or move recordings into a date-based folder structure",
    )
    p_rec_org.add_argument("source", help="source folder containing recordings (not scanned recursively)")
    p_rec_org.add_argument("--dest", required=True, help="destination root folder")
    p_rec_org.add_argument(
        "--template",
        default=None,
        help=(
            "relative destination template with {date}, {year}, {month}, {day}, "
            "{time}, {stem} and {ext} (default: config or {date}/{stem}{ext}; {ext} includes the dot)"
        ),
    )
    p_rec_org.add_argument(
        "--date-pattern",
        default=None,
        metavar="REGEX",
        help="optional regex with named groups year, month and day matched against the filename; falls back to modification time",
    )
    p_rec_org.add_argument(
        "--apply",
        action="store_true",
        help="move files; without this flag only a dry-run plan is printed and nothing changes",
    )
    p_rec_org.add_argument("--json", action="store_true", help="print a machine-readable plan and summary")

    p_relay = sub.add_parser("relay", help="render a MediaMTX SRT/RTMP relay config from a JSON spec")
    p_relay.add_argument("spec", help="path to a JSON relay specification")
    p_relay.add_argument(
        "--out",
        required=True,
        help="path for the generated MediaMTX YAML (keep it private: it can contain forward stream keys)",
    )
    p_relay.add_argument("--force", action="store_true", help="overwrite --out if it already exists")

    p_encoders = sub.add_parser("encoders", help="show documented IRL encoder compatibility profiles")
    p_encoders.add_argument("key", nargs="?", default=None, help="encoder profile key (for example obs, moblin, larix, irlpro, belabox)")
    p_encoders.add_argument(
        "--ingest",
        default=None,
        help="only show encoders that publish this protocol directly to the relay (rtmp or srt)",
    )

    p_mediamtx = sub.add_parser("mediamtx", help="inspect MediaMTX v3 paths, SRT and RTMP connections")
    p_mediamtx.add_argument(
        "--url",
        default=DEFAULT_MEDIAMTX_URL,
        help=f"MediaMTX API base URL (default: {DEFAULT_MEDIAMTX_URL})",
    )
    p_mediamtx.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S, help="request timeout in seconds")
    p_mediamtx.add_argument("--page", type=int, default=None, help="fetch only this 0-based page index")
    p_mediamtx.add_argument("--items-per-page", type=int, default=None, help="itemsPerPage query parameter")
    p_mediamtx.add_argument("--json", action="store_true", help="output normalized JSON")
    p_mediamtx.add_argument("target", choices=("paths", "srt", "rtmp"), help="resource to inspect")

    p_setup = sub.add_parser("setup", help="guided first-run setup, verification and diagnostics")
    setup_sub = p_setup.add_subparsers(dest="setup_command", required=True)

    p_init = setup_sub.add_parser("init", help="run the guided setup wizard")
    p_init.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_init.add_argument("--answers", default=None, help="JSON file with answers for non-interactive setup")
    p_init.add_argument("--relay-out", default=None, help="write the generated MediaMTX YAML to this path")
    p_init.add_argument("--force", action="store_true", help="overwrite --relay-out if it exists")
    p_init.add_argument("--show-secrets", action="store_true", help="print copyable ingest URLs with the real stream key")

    p_show = setup_sub.add_parser("show", help="show saved setup settings and progress with secrets masked")
    p_show.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_show.add_argument("--reveal", action="store_true", help="include copyable ingest URLs with the real stream key")

    p_verify = setup_sub.add_parser("verify", help="verify ingest, OBS and server connectivity")
    p_verify.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_verify.add_argument("--no-probe", action="store_true", help="validate config only; skip network probes")

    p_diag = setup_sub.add_parser("diagnose", help="export a diagnostic report with all secrets removed")
    p_diag.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_diag.add_argument("--out", default=None, help="write the JSON report to this file")
    p_diag.add_argument("--verify", action="store_true", help="include real connectivity checks in the report")

    p_export = setup_sub.add_parser("export", help="export safe setup settings without secrets")
    p_export.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_export.add_argument("--out", default=None, help="write the JSON export to this file")

    p_setup_relay = setup_sub.add_parser("relay", help="write the generated MediaMTX YAML from saved setup")
    p_setup_relay.add_argument("--config", default=None, help="path to the setup config JSON file")
    p_setup_relay.add_argument("--out", required=True, help="path for the generated MediaMTX YAML")
    p_setup_relay.add_argument("--force", action="store_true", help="overwrite --out if it already exists")

    p_portable_obs = setup_sub.add_parser(
        "portable-obs",
        help="prepare an isolated portable OBS Studio instance on Windows x64",
    )
    p_portable_obs.add_argument("--dest", required=True, help="isolated destination folder for portable OBS")
    p_portable_obs.add_argument("--zip-path", default=None, help="use an already downloaded local OBS ZIP")
    p_portable_obs.add_argument("--download-url", default=OBS_PORTABLE_ZIP_URL, help="OBS Windows x64 ZIP URL")
    p_portable_obs.add_argument("--sha256", default=OBS_PORTABLE_SHA256, help="expected 64-char SHA-256 hex digest")
    p_portable_obs.add_argument("--dashboard-url", default=DEFAULT_DASHBOARD_URL, help="local StreamKit dashboard URL")
    p_portable_obs.add_argument("--force", action="store_true", help="replace an existing non-empty destination")
    p_portable_obs.add_argument("--retries", type=int, default=2, help="download retry attempts")
    p_portable_obs.add_argument("--launch", action="store_true", help="intentionally launch portable OBS after setup")
    return parser


def _print_connect_report(report: Dict[str, Any]) -> None:
    print("StreamKit Connect")
    detected = report["detected"]
    addresses = detected["local_addresses"]
    print("Local IPv4: " + (", ".join(addresses["ipv4"]) or "none detected"))
    print("Local IPv6: " + (", ".join(addresses["ipv6"]) or "none detected"))
    public = detected["public_ip"]
    if public["status"] == "ok":
        print(f"Public IP: {public['address']} (via {public['source']})")
    else:
        print("Public IP: " + str(public.get("reason") or public["status"]))
    nat = detected["nat"]
    if nat.get("suspected_cgnat") is True:
        print("NAT: CGNAT suspected (100.64.0.0/10)")
    elif nat.get("suspected_cgnat") is False:
        print("NAT: no carrier-grade NAT range detected")
    deps = detected["dependencies"]
    print("Dependencies: " + ", ".join(f"{name}={info['status']}" for name, info in deps.items()))
    recommended = report["recommended"]
    print(f"Recommended mode: {recommended}")
    for mode in report["modes"]:
        print(f"  [{mode['status']}] {mode['label']}: {mode['reason']}")
    chosen = next(m for m in report["modes"] if m["mode"] == recommended)
    encoder = chosen.get("encoder")
    if encoder:
        print(f"Encoder host ({recommended}): {encoder['host']}")
        print(f"  SRT:  {encoder['srt_url']}")
        print(f"  RTMP: {encoder['rtmp_url']}")
        if not report.get("secrets_included"):
            print("  Stream key is masked. Add --reveal to print the real encoder URL.")
    print("Next steps:")
    for step in report["next_steps"]:
        print(f"  - {step}")


def _manage_paths(args: argparse.Namespace) -> Tuple[Path, Path]:
    data_dir = Path.home() / ".streamkit" / "mediamtx"
    pid_file = Path(args.pid_file).expanduser() if getattr(args, "pid_file", None) else data_dir / "mediamtx.pid"
    log_file = Path(args.log_file).expanduser() if getattr(args, "log_file", None) else data_dir / "mediamtx.log"
    return pid_file, log_file


def _run_manage_command(args: argparse.Namespace) -> int:
    command = args.manage_command
    if command == "install":
        target = Path(args.dir).expanduser() if args.dir else Path.home() / ".streamkit" / "mediamtx"
        result = install_mediamtx(target, version=args.version, force=args.force)
        print(json.dumps(result, indent=2))
        return 0
    if command == "configure":
        store = _setup_store(args.config)
        config = _load_setup_or_fail(store)
        if args.phone_ip is not None:
            if config.deployment != "local":
                raise ValueError("Phone input requires a relay on the OBS computer")
            target = write_mediamtx_config(config.relay_config(), args.out, force=args.force, phone_ip=args.phone_ip)
        else:
            target = configure_mediamtx(config, args.out, force=args.force)
        print(json.dumps({"config_path": str(target)}, indent=2))
        return 0
    pid_file, log_file = _manage_paths(args)
    if command == "start":
        binary = (
            Path(args.binary).expanduser()
            if args.binary
            else Path.home() / ".streamkit" / "mediamtx" / ("mediamtx.exe" if os.name == "nt" else "mediamtx")
        )
        result = start_mediamtx(
            binary,
            args.config,
            pid_file=pid_file,
            log_file=log_file,
            api_port=args.api_port,
            startup_timeout=args.timeout,
        )
        print(json.dumps(result, indent=2))
        return 0
    if command == "stop":
        print(json.dumps(stop_mediamtx(pid_file), indent=2))
        return 0
    if command == "status":
        print(json.dumps(mediamtx_status(pid_file, api_port=args.api_port), indent=2))
        return 0
    raise ValueError(f"unknown manage command: {command!r}")


# -- setup CLI helpers ------------------------------------------------------


def _setup_store(path: Optional[str]) -> SetupStore:
    return SetupStore(path)


def _load_setup_or_fail(store: SetupStore) -> SetupConfig:
    config = store.load()
    if config is None:
        raise ValueError(f"no setup config found at {store.path}; run 'streamkit setup' first")
    return config


def _setup_summary(
    config: SetupConfig,
    *,
    store: SetupStore,
    reveal: bool = False,
    relay_path: Optional[Path] = None,
) -> Dict[str, Any]:
    payload = public_setup_payload(config, configured=True)
    payload["config_path"] = str(store.path)
    payload["test_stream"] = test_stream_instructions(config, reveal=reveal)
    payload["deployment_instructions"] = deployment_instructions(config)
    if relay_path is not None:
        payload["relay_path"] = str(relay_path)
    if reveal:
        payload["endpoints_revealed"] = ingest_endpoints(config, reveal=True)
    return payload


def _ask_text(prompt: str, default: str) -> str:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{prompt}{suffix}: ").strip()
    except EOFError:
        raise ValueError("setup input ended early") from None
    return value if value else default


def _ask_yes_no(prompt: str, default: bool) -> bool:
    marker = "Y/n" if default else "y/N"
    try:
        answer = input(f"{prompt} [{marker}]: ").strip().lower()
    except EOFError:
        raise ValueError("setup input ended early") from None
    if not answer:
        return default
    if answer in ("y", "yes", "j", "ja"):
        return True
    if answer in ("n", "no", "nein"):
        return False
    print("Please answer yes or no.")
    return _ask_yes_no(prompt, default)


def _ask_valid(prompt: str, default: str, validator: Callable[[str], Any]) -> Any:
    while True:
        raw = _ask_text(prompt, default)
        try:
            return validator(raw)
        except ValueError as exc:
            print(f"Error: {exc}")


def _field_validator(current: SetupConfig, field_name: str) -> Callable[[str], Any]:
    def validator(value: str) -> Any:
        candidate = _change(current, **{field_name: value})
        return getattr(candidate, field_name)

    return validator


def _change(current: SetupConfig, **changes: Any) -> SetupConfig:
    data = current.to_dict()
    data.pop("version", None)
    data.update(changes)
    return SetupConfig.from_dict(data)


def _ask_choice(prompt: str, options: Dict[str, Dict[str, Any]], current: str) -> str:
    keys = list(options)
    print(prompt)
    for index, key in enumerate(keys, start=1):
        info = options[key]
        print(f"  {index}. {info['label']} - {info['description']}")
    default_index = str(keys.index(current) + 1) if current in keys else "1"
    while True:
        raw = _ask_text("Choose a number", default_index)
        if raw.isdigit() and 1 <= int(raw) <= len(keys):
            return keys[int(raw) - 1]
        print(f"Error: choose a number from 1 to {len(keys)}")


def _ask_port(prompt: str, default: int) -> int:
    def validator(raw: str) -> int:
        try:
            value = int(raw)
        except ValueError:
            raise ValueError("Enter a whole number between 1 and 65535.") from None
        if not 1 <= value <= 65535:
            raise ValueError("Port must be between 1 and 65535.")
        return value

    return _ask_valid(prompt, str(default), validator)


def _ask_int(prompt: str, default: int, *, minimum: int, maximum: int) -> int:
    def validator(raw: str) -> int:
        try:
            value = int(raw)
        except ValueError:
            raise ValueError("Enter a whole number.") from None
        if not minimum <= value <= maximum:
            raise ValueError(f"Value must be between {minimum} and {maximum}.")
        return value

    return _ask_valid(prompt, str(default), validator)


def _ask_float(prompt: str, default: float, *, positive: bool = False, allow_zero: bool = True) -> float:
    def validator(raw: str) -> float:
        try:
            value = float(raw)
        except ValueError:
            raise ValueError("Enter a number.") from None
        if not math.isfinite(value):
            raise ValueError("Enter a finite number.")
        if positive and value <= 0:
            raise ValueError("Value must be greater than zero.")
        if not allow_zero and value < 0:
            raise ValueError("Value must not be negative.")
        return value

    return _ask_valid(prompt, f"{default:g}", validator)


def _ask_key(prompt: str, current: SetupConfig, field_name: str, fallback: str) -> str:
    existing_value = current.stream_key if field_name == "stream_key" else current.backup_stream_key
    helper = "leave blank to keep the saved key" if existing_value else f"leave blank for {fallback!r}"
    while True:
        try:
            raw = input(f"{prompt} ({helper}): ").strip()
        except EOFError:
            raise ValueError("setup input ended early") from None
        value = raw if raw else (existing_value or fallback)
        try:
            candidate = _change(current, **{field_name: value})
            return getattr(candidate, field_name)
        except ValueError as exc:
            print(f"Error: {exc}")


def _run_setup_init(args: argparse.Namespace) -> int:
    store = _setup_store(args.config)
    existing = store.load()
    if args.answers:
        try:
            raw = Path(args.answers).read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"could not read setup answers: {exc}") from None
        try:
            answers = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid setup answers JSON: {exc}") from None
        if not isinstance(answers, dict):
            raise ValueError("setup answers must be a JSON object")
        base = existing or SetupConfig()
        payload = dict(answers)
        payload.pop("version", None)
        updated = apply_setup_update(base, payload)
        if "completed_steps" not in answers:
            updated = updated.with_completed("deployment", "source", "ingest", "obs", "automation")
        store.save(updated)
        relay_path = None
        if args.relay_out:
            relay_path = write_setup_relay(updated, args.relay_out, force=args.force)
        print(
            json.dumps(
                _setup_summary(updated, store=store, reveal=args.show_secrets, relay_path=relay_path),
                indent=2,
            )
        )
        return 0

    config = existing or SetupConfig()
    print("StreamKit setup wizard")
    print(f"Saved settings: {store.path} (private file)")
    print("Press Enter to keep the value in brackets.")

    # Step 1: deployment.
    deployment = _ask_choice("Step 1/6: Choose deployment type", DEPLOYMENTS, config.deployment)
    if deployment != config.deployment:
        # Use the new deployment's suggested host only when the old value was a default.
        old_default = DEPLOYMENTS[config.deployment]["default_advertise_host"]
        new_default = DEPLOYMENTS[deployment]["default_advertise_host"]
        if config.advertise_host == old_default:
            config = _change(config, deployment=deployment, advertise_host=new_default)
        else:
            config = _change(config, deployment=deployment)
    config = config.with_completed("deployment")
    store.save(config)
    print(f"Progress saved: {config.progress()['completed']}/6")
    print("Notes:")
    for note in DEPLOYMENTS[deployment]["notes"]:
        print(f"  - {note}")

    # Step 2: source.
    source = _ask_choice("Step 2/6: Choose streaming source", SOURCES, config.source)
    if source != config.source:
        config = _change(
            config,
            source=source,
            preferred_protocol=SOURCES[source]["default_protocol"],
        )
    else:
        config = _change(config, source=source)
    config = config.with_completed("source")
    store.save(config)
    print(f"Progress saved: {config.progress()['completed']}/6")

    # Step 3: ingest.
    print("Step 3/6: Configure ingest")
    protocol_default = config.preferred_protocol
    protocol = _ask_choice_plain("Preferred protocol for the setup instructions (rtmp or srt)", list(PROTOCOLS), protocol_default)
    advertise_host = _ask_valid(
        "Server address (IP or hostname reachable by the encoder)",
        config.advertise_host,
        _field_validator(config, "advertise_host"),
    )
    config = _change(config, advertise_host=advertise_host)
    rtmp_port = _ask_port("RTMP port", config.rtmp_port)
    config = _change(config, rtmp_port=rtmp_port)
    srt_port = _ask_port("SRT port", config.srt_port)
    config = _change(config, srt_port=srt_port)
    latency = _ask_int("SRT latency in milliseconds", config.srt_min_latency_ms, minimum=1, maximum=60000)
    config = _change(config, srt_min_latency_ms=latency)
    print("The stream key is stored only in the private setup file.")
    stream_key = _ask_key("Stream key / ingest path name", config, "stream_key", "main")
    config = _change(config, stream_key=stream_key)
    has_backup = config.backup_stream_key is not None
    if _ask_yes_no("Add a backup ingest path for source failover (not network bonding)?", has_backup):
        backup_key = _ask_key("Backup stream key / ingest path name", config, "backup_stream_key", "backup")
        config = _change(config, backup_stream_key=backup_key)
    else:
        config = _change(config, backup_stream_key=None)
    config = _change(config, preferred_protocol=protocol)
    config = config.with_completed("ingest")
    store.save(config)
    print(f"Progress saved: {config.progress()['completed']}/6")
    print("Ingest address (masked): " + ingest_endpoints(config)["primary"][f"{protocol}_url"])

    # Step 4: OBS.
    print("Step 4/6: Connect OBS")
    obs_host = _ask_valid(
        "OBS WebSocket host",
        config.obs_host,
        _field_validator(config, "obs_host"),
    )
    config = _change(config, obs_host=obs_host)
    obs_port = _ask_port("OBS WebSocket port", config.obs_port)
    config = _change(config, obs_port=obs_port)
    obs_tls = _ask_yes_no("Use TLS (wss://) for OBS WebSocket?", config.obs_tls)
    config = _change(config, obs_tls=obs_tls)
    saved_password = config.obs_password
    prompt = "OBS WebSocket password (leave blank to keep the saved password)" if saved_password else "OBS WebSocket password (leave blank if not set)"
    try:
        password_input = getpass.getpass(prompt + ": ")
    except (EOFError, KeyboardInterrupt):
        raise ValueError("setup input ended early") from None
    if password_input:
        config = _change(config, obs_password=password_input)
    print(f"OBS WebSocket URL: {config.obs_ws_url()}")
    if _ask_yes_no("Test the OBS connection now?", True):
        from .obs_probe import probe_obs

        result = probe_obs(config.obs_host, config.obs_port, password=config.obs_password or None, tls=config.obs_tls, timeout=2.0)
        if result.ok:
            print(f"OBS connected (obs-websocket {result.obs_websocket_version or 'unknown'}).")
            print("Scenes: " + (", ".join(result.scenes) if result.scenes else "(none reported)"))
            if result.current_scene:
                print(f"Current program scene: {result.current_scene}")
        else:
            print(f"OBS connection failed: {result.error}")
            print("You can fix OBS and test again with 'streamkit setup verify'.")
    config = config.with_completed("obs")
    store.save(config)
    print(f"Progress saved: {config.progress()['completed']}/6")

    # Step 5: automation.
    print("Step 5/6: Configure automation")
    default_mapping = {
        "live_scene": "Live scene",
        "brb_scene": "BRB scene",
        "connection_lost_scene": "Connection lost scene",
        "reconnecting_scene": "Reconnecting scene",
    }
    for field_name, label in default_mapping.items():
        value = _ask_valid(
            label,
            getattr(config, field_name),
            _field_validator(config, field_name),
        )
        config = _change(config, **{field_name: value})
    low = _ask_float("Low bitrate threshold in kbps", config.low_bitrate_kbps, positive=True, allow_zero=False)
    config = _change(config, low_bitrate_kbps=low)
    recovery = _ask_float("Recovery delay in seconds", config.recovery_delay_s, allow_zero=True)
    config = _change(config, recovery_delay_s=recovery)
    config = config.with_completed("automation")
    store.save(config)
    print(f"Progress saved: {config.progress()['completed']}/6")

    # Step 6: verify.
    print("Step 6/6: Verify setup")
    if _ask_yes_no("Run connectivity checks now? (MediaMTX and OBS must be running)", True):
        report = verify_setup(config, probe=True, timeout=2.0)
        for check in report["checks"]:
            marker = {"ok": "OK", "failed": "FAILED", "warning": "WARN", "skipped": "SKIPPED"}.get(check["status"], check["status"])
            print(f"  [{marker}] {check['label']}: {check['detail']}")
        if report["discovered_scenes"]:
            print("Scenes found in OBS: " + ", ".join(report["discovered_scenes"]))
        for item in report["troubleshooting"]:
            print(f"How to fix {item['check']}:")
            for suggestion in item["suggestions"]:
                print(f"  - {suggestion}")
        if report["status"] == "ok":
            config = config.with_verification(True)
            print("All checks passed. Setup verified.")
        else:
            print("Some checks did not pass yet. Fix the items above and run 'streamkit setup verify'.")
    store.save(config)
    print(f"Progress: {config.progress()['completed']}/6 ({config.progress()['percent']}%)")

    # Relay config.
    relay_path = None
    if args.relay_out:
        relay_path = write_setup_relay(config, args.relay_out, force=args.force)
        print(f"MediaMTX config written: {relay_path}")
    elif _ask_yes_no("Write the MediaMTX relay config now?", True):
        default_relay = str(Path.cwd() / "mediamtx.yml")
        target = _ask_text("Path for MediaMTX config", default_relay)
        force = args.force
        if Path(target).exists() and not force:
            force = _ask_yes_no(f"{target} exists. Overwrite it?", False)
        if force or not Path(target).exists():
            relay_path = write_setup_relay(config, target, force=force)
            print(f"MediaMTX config written: {relay_path}")
        else:
            print("Kept the existing MediaMTX config. Generate a new one later with 'streamkit setup relay --out PATH'.")

    reveal = args.show_secrets or _ask_yes_no("Show the copyable ingest URL with the real stream key now?", False)
    summary = _setup_summary(config, store=store, reveal=reveal, relay_path=relay_path)
    print(json.dumps(summary, indent=2))
    if not reveal:
        print("Stream key hidden. Run 'streamkit setup show --reveal' to print the copyable ingest URL.")
    return 0


def _ask_choice_plain(prompt: str, options: List[str], current: str) -> str:
    print(prompt)
    for index, option in enumerate(options, start=1):
        print(f"  {index}. {option}")
    default_index = str(options.index(current) + 1) if current in options else "1"
    while True:
        raw = _ask_text("Choose a number", default_index)
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1]
        print(f"Error: choose a number from 1 to {len(options)}")


def _run_setup_command(args: argparse.Namespace) -> int:
    command = args.setup_command
    store = _setup_store(getattr(args, "config", None))
    if command == "init":
        return _run_setup_init(args)
    if command == "show":
        config = _load_setup_or_fail(store)
        summary = _setup_summary(config, store=store, reveal=args.reveal)
        print(json.dumps(summary, indent=2))
        return 0
    if command == "verify":
        config = _load_setup_or_fail(store)
        report = verify_setup(config, probe=not args.no_probe)
        if report["status"] == "ok":
            updated = config.with_verification(True)
            store.save(updated)
        elif config.verified_at is not None:
            store.save(config.with_verification(False))
        print(json.dumps(report, indent=2))
        return 1 if report["status"] == "failed" else 0
    if command == "diagnose":
        config = store.load()
        if args.config and config is None:
            raise ValueError(f"no setup config found at {store.path}")
        verification = verify_setup(config, probe=True) if (config is not None and args.verify) else None
        report = build_diagnostic_report(config, verification=verification)
        if args.out:
            target = Path(args.out)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            print(json.dumps({"report_path": str(target)}, indent=2))
        else:
            print(json.dumps(report, indent=2))
        return 0
    if command == "export":
        config = _load_setup_or_fail(store)
        payload = config.safe_export()
        text = json.dumps(payload, indent=2) + "\n"
        if args.out:
            target = Path(args.out)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
            print(json.dumps({"export_path": str(args.out)}, indent=2))
        else:
            print(text, end="")
        return 0
    if command == "relay":
        config = _load_setup_or_fail(store)
        target = write_setup_relay(config, args.out, force=args.force)
        print(json.dumps({"config_path": str(target)}, indent=2))
        return 0
    if command == "portable-obs":
        result = prepare_portable_obs(
            args.dest,
            zip_path=args.zip_path,
            download_url=args.download_url,
            expected_sha256=args.sha256,
            dashboard_url=args.dashboard_url,
            force=args.force,
            retries=args.retries,
        )
        if args.launch:
            proc = launch_portable_obs(args.dest, confirm=True)
            result["launched_pid"] = proc.pid
        print(json.dumps(result, indent=2))
        return 0
    raise ValueError(f"unknown setup command: {command!r}")


def _batch_lines(source: str):
    def entries(stream):
        for lineno, raw in enumerate(stream, 1):
            line = raw.strip()
            if line:
                yield lineno, line

    if source == "-":
        yield from entries(sys.stdin)
        return
    with open(source, "r", encoding="utf-8", errors="replace") as stream:
        yield from entries(stream)


def _run_batch(command: str, source: str) -> int:
    """Process one URL per line and print one JSON object per non-empty line.

    Errors never include the line's text or parser details that may contain a
    secret. Exit code: 0 if every line succeeded, 1 if any line failed.
    """
    ok = failed = 0
    try:
        for lineno, line in _batch_lines(source):
            if command == "parse":
                try:
                    parsed = parse_ingest(mask_ingest(line))
                except ValueError:
                    entry, passed = {"line": lineno, "ok": False, "error": "invalid ingest URL"}, False
                else:
                    entry, passed = {"line": lineno, "ok": True, "data": parsed.to_dict()}, True
            else:
                try:
                    masked = mask_ingest(line)
                except ValueError:
                    entry, passed = {"line": lineno, "ok": False, "error": "invalid ingest URL"}, False
                else:
                    entry, passed = {"line": lineno, "ok": True, "masked": masked}, True
            print(json.dumps(entry))
            if passed:
                ok += 1
            else:
                failed += 1
    except OSError as exc:
        raise ValueError(f"cannot read batch input {source!r}: {exc.strerror or exc}") from None
    print(f"batch: {ok} ok, {failed} failed", file=sys.stderr)
    return 1 if failed else 0


def main(argv: Optional[List[str]] = None) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    if raw and raw[0] == "setup":
        if len(raw) == 1:
            raw.append("init")
        elif raw[1].startswith("-") and raw[1] not in ("-h", "--help"):
            raw.insert(1, "init")
    args = build_parser().parse_args(raw)
    if args.command == "dashboard":
        from .server import main as serve_dashboard

        serve = ["--host", args.host, "--port", str(args.port)]
        for allowed_host in args.allowed_host:
            serve.extend(["--allowed-host", allowed_host])
        if args.setup_path:
            serve.extend(["--setup-path", args.setup_path])
        if args.registry_path:
            serve.extend(["--registry-path", args.registry_path])
        if args.alert_path:
            serve.extend(["--alert-path", args.alert_path])
        if args.state_path:
            serve.extend(["--state-path", args.state_path])
        if args.tls_cert:
            serve.extend(["--tls-cert", args.tls_cert])
        if args.tls_key:
            serve.extend(["--tls-key", args.tls_key])
        return serve_dashboard(serve)
    try:
        if args.command == "config":
            explicit = args.sub_config if args.sub_config is not None else args.tool_config
            if args.config_command == "path":
                path, is_explicit = resolve_config_path(explicit)
                payload = {"path": str(path), "explicit": is_explicit, "exists": path.is_file()}
                if args.json:
                    print(json.dumps(payload, indent=2))
                else:
                    print(path)
                return 0
            loaded = load_config(explicit)
            if args.config_command == "show":
                payload = {
                    "path": str(loaded.path),
                    "explicit": loaded.explicit,
                    "exists": loaded.exists,
                    "config": loaded.data,
                }
                if args.json:
                    print(json.dumps(payload, indent=2))
                else:
                    print(f"Config path: {loaded.path}")
                    print("File: present" if loaded.exists else "File: not found (using built-in defaults)")
                    print(f"schema_version: {loaded.data['schema_version']}")
                    tools = loaded.data["tools"]
                    print(f"watchdog.drop_after: {tools['watchdog']['drop_after']}")
                    print(f"watchdog.recover_after: {tools['watchdog']['recover_after']}")
                    print(f"presets.max_kbps: {tools['presets']['max_kbps']}")
                    print(f"recordings.template: {tools['recordings']['template']}")
                return 0
            payload = {
                "path": str(loaded.path),
                "explicit": loaded.explicit,
                "exists": loaded.exists,
                "valid": True,
                "config": loaded.data,
            }
            if args.json:
                print(json.dumps(payload, indent=2))
            elif loaded.exists:
                print(f"Config is valid: {loaded.path}")
            else:
                print(f"Config file not found at {loaded.path}; built-in defaults are valid.")
            return 0
        if args.command == "setup":
            return _run_setup_command(args)
        elif args.command == "connect":
            from .connect import build_connect_report

            store = _setup_store(args.config)
            config = store.load()
            if args.config and config is None:
                raise ValueError(f"no setup config found at {store.path}")
            report = build_connect_report(
                config,
                probe_public_ip=args.probe_public_ip,
                public_host=args.public_host,
                vpn_host=args.vpn_host,
                relay_host=args.relay_host,
                scenario=args.scenario,
                reveal=args.reveal,
            )
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                _print_connect_report(report)
            return 0
        elif args.command == "manage":
            return _run_manage_command(args)
        if args.command == "diagnose":
            from .diagnostics import build_installation_report

            report = build_installation_report()
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                system = report["os"]
                print(f"StreamKit {report['streamkit_version']} (Python {report['python_version']})")
                print(f"OS: {system['name']} {system['release']} ({system['architecture']})")
                for check in report["checks"]:
                    print(f"[{check['status'].upper()}] {check['kind']} {check['name']}")
                print("Scope: installation only. No setup or connections were checked.")
            if report["status"] != "ok":
                print("error: installation checks failed. Reinstall StreamKit from the official release or source.", file=sys.stderr)
                return 2
        elif args.command == "parse":
            if (args.url is None) == (args.batch is None):
                raise ValueError("provide an ingest URL or --batch FILE")
            if args.batch is not None:
                return _run_batch("parse", args.batch)
            try:
                parsed = parse_ingest(mask_ingest(args.url) if args.mask else args.url)
            except ValueError:
                if args.mask:
                    # Parser diagnostics can include user-provided parameter values.
                    raise ValueError("invalid ingest URL (details masked)") from None
                raise
            print(json.dumps(parsed.to_dict(), indent=2))
        elif args.command == "mask":
            if (args.url is None) == (args.batch is None):
                raise ValueError("provide an ingest URL or --batch FILE")
            if args.batch is not None:
                return _run_batch("mask", args.batch)
            print(mask_ingest(args.url))
        elif args.command == "overlay":
            overlay = render_overlay(args.kind, args.text, args.background)
            if args.out:
                # Avoid overwriting a file that OBS might already be using.
                with args.out.open("x", encoding="utf-8") as destination:
                    destination.write(overlay)
            else:
                print(overlay, end="")
        elif args.command == "presets":
            if args.profiles is not None:
                if args.height is not None or args.fps is not None:
                    raise ValueError("use either --profiles FILE or height and fps, not both")
                if args.portrait or args.square:
                    raise ValueError("--portrait and --square cannot be combined with --profiles")
                if args.max_kbps is not None:
                    raise ValueError("--max-kbps cannot be combined with --profiles")
                custom = load_profiles(args.profiles)
                entries = [
                    preset_catalog_entry(preset, source="built-in")
                    for preset in (*PRESETS, *PORTRAIT_PRESETS, *SQUARE_PRESETS)
                ]
                entries.extend(profile.to_dict() for profile in custom)
                print(json.dumps({"profiles_path": str(Path(args.profiles)), "presets": entries}, indent=2))
                return 0
            if args.height is None or args.fps is None:
                raise ValueError("height and fps are required (or use --profiles FILE)")
            if args.portrait:
                preset = recommend_portrait_preset(args.fps)
            elif args.square:
                preset = recommend_square_preset(args.fps)
            else:
                preset = recommend_preset(args.height, args.fps)

            loaded = load_config(args.tool_config)
            max_kbps = resolve_setting(
                loaded, "presets", "max_kbps", cli_value=args.max_kbps, env_var=ENV_PRESETS_MAX
            )
            out = {
                "name": preset.name,
                "width": preset.width,
                "height": preset.height,
                "fps": preset.fps,
                "video_kbps": preset.video_kbps,
                "audio_kbps": preset.audio_kbps,
                "total_kbps": preset.total_kbps,
                "warnings": check_ceiling(preset.total_kbps, max_kbps),
            }
            print(json.dumps(out, indent=2))
        elif args.command == "brb":
            collection = brb_scene_collection(
                text=args.text,
                image_path=args.image,
                text_source_id=args.text_source,
            )
            data = json.dumps(collection, indent=2)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as handle:
                    handle.write(data + "\n")
            else:
                print(data)
        elif args.command == "watchdog":
            if args.heartbeats is not None and args.silence_timeout is not None:
                raise ValueError(
                    "--silence-timeout is for live input only and cannot be combined with --heartbeats"
                )
            loaded = load_config(args.tool_config)
            drop_after = resolve_setting(
                loaded, "watchdog", "drop_after", cli_value=args.drop_after, env_var=ENV_WATCHDOG_DROP
            )
            recover_after = resolve_setting(
                loaded, "watchdog", "recover_after", cli_value=args.recover_after, env_var=ENV_WATCHDOG_RECOVER
            )
            dog = StreamWatchdog(
                drop_after_s=drop_after,
                recover_after_s=recover_after,
                silence_timeout_s=args.silence_timeout,
            )
            events: Optional[List[WatchEvent]] = [] if args.json else None
            summary = WatchRunSummary()
            if args.heartbeats is not None:
                _run_watchdog_heartbeats_file(dog, args.heartbeats, events, summary)
            elif args.silence_timeout is None:
                for lineno, raw_line in enumerate(sys.stdin, start=1):
                    _update_watchdog(dog, raw_line, lineno, events=events, summary=summary)
            else:
                _watchdog_with_silence(dog, events=events, summary=summary)
            if args.json:
                _print_watchdog_json(events or [], summary)
        elif args.command == "plugins":
            result = discover_plugins(args.dir)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(format_plugin_table(result))
            return 0
        elif args.command == "recordings":
            loaded = load_config(args.tool_config)
            template = resolve_setting(
                loaded, "recordings", "template", cli_value=args.template, env_var=ENV_RECORDINGS_TEMPLATE
            )
            result = organize_recordings(
                args.source,
                args.dest,
                template=template,
                apply=args.apply,
                date_pattern=args.date_pattern,
            )
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(format_recordings_plan(result))
            return 0 if result["ok"] else 1
        elif args.command == "relay":
            config = load_relay_spec(args.spec)
            target = write_mediamtx_config(config, args.out, force=args.force)
            summary = relay_summary(config)
            summary["config_path"] = str(target)
            print(json.dumps(summary, indent=2))
        elif args.command == "encoders":
            if args.ingest is not None and args.key is not None:
                raise ValueError("use either an encoder key or --ingest, not both")
            if args.ingest is not None:
                profiles = [profile.to_dict() for profile in profiles_for_ingest(args.ingest)]
                out = {"ingest": args.ingest.strip().lower(), "profiles": profiles}
            elif args.key is not None:
                out = get_encoder_profile(args.key).to_dict()
            else:
                out = {
                    "verified_on": VERIFIED_ON,
                    "hardware_or_app_tested": False,
                    "profiles": [profile.to_dict() for profile in list_encoder_profiles()],
                }
            print(json.dumps(out, indent=2))
        elif args.command == "mediamtx":
            client = MediaMTXClient(args.url, timeout=args.timeout)
            if args.target == "paths":
                items = client.list_paths(page=args.page, items_per_page=args.items_per_page)
            elif args.target == "srt":
                items = client.list_srt_conns(page=args.page, items_per_page=args.items_per_page)
            else:
                items = client.list_rtmp_conns(page=args.page, items_per_page=args.items_per_page)
            if args.json:
                print(json.dumps({"target": args.target, "items": [item.to_dict() for item in items]}, indent=2))
            else:
                print(format_mediamtx_summary(args.target, items))
    except (ValueError, OSError, MediaMTXManagerError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0
