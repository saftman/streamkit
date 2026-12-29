"""StreamKit Connect: guided detection of usable remote streaming paths.

The module inspects local addresses, optional public IP information, installed
dependencies and port availability, then explains which connection modes can
work: local PC, local network, direct internet (port forwarding), VPN
(WireGuard) or an optional self-hosted relay. It never changes router,
firewall or VPN settings and never contacts an external service unless the
caller explicitly enables the public IP lookup.
"""

from __future__ import annotations

import ipaddress
import re
import shutil
import time
from dataclasses import replace
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .netcheck import detect_local_addresses, detect_public_ip, is_loopback_host, port_is_free
from .setup import SetupConfig, ingest_endpoints

CONNECT_MODES: Sequence[str] = ("local", "lan", "direct", "vpn", "relay")
SCENARIOS: Sequence[str] = ("auto", "local", "lan", "remote")

MODE_INFO: Dict[str, Dict[str, str]] = {
    "local": {
        "label": "Local PC",
        "description": "OBS or an encoder on this computer sends to 127.0.0.1. Not reachable from a phone on mobile data.",
    },
    "lan": {
        "label": "Local network / Wi-Fi",
        "description": "A phone on the same Wi-Fi sends to this computer's LAN address.",
    },
    "direct": {
        "label": "Direct internet connection",
        "description": "Requires a public address, router port forwarding and a firewall rule for only the ingest ports.",
    },
    "vpn": {
        "label": "Secure VPN connection",
        "description": "WireGuard on the phone reaches the home PC through a reachable endpoint or a relay.",
    },
    "relay": {
        "label": "Self-hosted relay",
        "description": "An optional reachable relay (VPS or home server) accepts the stream; works even behind CGNAT.",
    },
}


def _private_address(addresses: Mapping[str, Sequence[str]]) -> Optional[str]:
    for value in addresses.get("ipv4", []):
        try:
            if ipaddress.ip_address(value).is_private:
                return value
        except ValueError:
            continue
    for value in addresses.get("ipv6", []):
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            continue
        # Global IPv6 addresses are usable both on LAN and directly.
        if address.is_private or address.is_global:
            return value
    ipv4 = list(addresses.get("ipv4", []))
    ipv6 = list(addresses.get("ipv6", []))
    if ipv4:
        return ipv4[0]
    if ipv6:
        return ipv6[0]
    return None


def classify_nat(
    public_ip: Optional[str],
    local_addresses: Mapping[str, Sequence[str]],
) -> Dict[str, Any]:
    """Classify likely CGNAT/DS-Lite limits from the detected public address.

    StreamKit cannot read the router's WAN address without UPnP, so a missing
    'match' is reported as unknown instead of guessed.
    """
    reasons: List[str] = []
    suspected_cgnat: Optional[bool] = None
    ds_lite_possible: Optional[bool] = None
    if not public_ip:
        return {
            "suspected_cgnat": None,
            "ds_lite_possible": None,
            "reasons": [
                "Public IP not checked. Run with probe_public_ip (CLI: --probe-public-ip) "
                "or enter the public address reported by your router.",
            ],
        }
    try:
        address = ipaddress.ip_address(public_ip)
    except ValueError:
        raise ValueError("public_ip must be a valid IP address") from None
    if address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10"):
        suspected_cgnat = True
        reasons.append(
            "The public address is in 100.64.0.0/10 (carrier-grade NAT shared address space). "
            "Incoming connections from the internet will probably fail."
        )
    else:
        suspected_cgnat = False
        reasons.append(
            "The public address is not in the carrier-grade NAT range. If your router reports a different "
            "WAN address, your provider may still use NAT."
        )
    reasons.append("DS-Lite cannot be determined from local addresses and a public IP echo alone.")
    return {"suspected_cgnat": suspected_cgnat, "ds_lite_possible": ds_lite_possible, "reasons": reasons}


def check_dependency(name: str) -> Dict[str, Any]:
    path = shutil.which(name)
    if path:
        return {"status": "found", "path": path}
    return {"status": "missing", "path": None}


def check_ports(config: SetupConfig, *, host: str = "0.0.0.0") -> List[Dict[str, Any]]:
    """Report whether the configured local ingest and API ports can be bound."""
    entries = [
        ("rtmp", "tcp", config.rtmp_port),
        ("srt", "udp", config.srt_port),
        ("api", "tcp", config.api_port),
        ("metrics", "tcp", config.metrics_port),
    ]
    results: List[Dict[str, Any]] = []
    for name, kind, port in entries:
        bind_host = "127.0.0.1" if name in ("api", "metrics") else host
        free = port_is_free(bind_host, port, kind=kind)
        results.append(
            {
                "name": name,
                "protocol": kind,
                "port": port,
                "host": bind_host,
                "free": free,
                "status": "free" if free else "in_use",
            }
        )
    return results


def _remote_encoder_urls(config: SetupConfig, host: str, *, reveal: bool) -> Dict[str, Any]:
    if is_loopback_host(host):
        raise ValueError("remote encoder URLs must never use localhost or a loopback address")
    replaced = replace(config, advertise_host=host)
    primary = ingest_endpoints(replaced, reveal=reveal)["primary"]
    return {
        "host": host,
        "rtmp_url": primary["rtmp_url"],
        "obs_rtmp_server": primary["obs_rtmp_server"],
        "obs_stream_key": primary["obs_stream_key"],
        "srt_url": primary["srt_url"],
        "rtmp_port": config.rtmp_port,
        "srt_port": config.srt_port,
        "srt_latency_ms": config.srt_min_latency_ms,
    }


def _local_encoder_urls(config: SetupConfig, *, reveal: bool) -> Dict[str, Any]:
    local_config = replace(config, advertise_host="127.0.0.1")
    primary = ingest_endpoints(local_config, reveal=reveal)["primary"]
    return {
        "host": "127.0.0.1",
        "rtmp_url": primary["rtmp_url"],
        "obs_rtmp_server": primary["obs_rtmp_server"],
        "obs_stream_key": primary["obs_stream_key"],
        "srt_url": primary["srt_url"],
        "rtmp_port": config.rtmp_port,
        "srt_port": config.srt_port,
        "srt_latency_ms": config.srt_min_latency_ms,
    }


def _mode(
    mode: str,
    status: str,
    reason: str,
    encoder_urls: Optional[Dict[str, Any]] = None,
    **extra: Any,
) -> Dict[str, Any]:
    info = MODE_INFO[mode]
    payload: Dict[str, Any] = {
        "mode": mode,
        "label": info["label"],
        "description": info["description"],
        "status": status,
        "reason": reason,
        "encoder": encoder_urls,
    }
    payload.update(extra)
    return payload


def _recommend(scenario: str, modes: Mapping[str, Mapping[str, Any]], nat: Mapping[str, Any]) -> str:
    if scenario == "local":
        return "local"
    if scenario == "lan":
        return "lan" if modes["lan"]["status"] == "available" else "local"
    if scenario == "auto":
        # Prefer a path that needs no router changes or outside server.
        if modes["lan"]["status"] == "available" and not modes["direct"].get("public_host"):
            return "lan"
    if nat.get("suspected_cgnat"):
        if modes["vpn"]["status"] == "needs_setup" and modes["vpn"].get("encoder"):
            return "vpn"
        return "relay"
    if modes["direct"].get("encoder") and modes["direct"]["status"] != "unavailable":
        return "direct"
    if modes["vpn"].get("encoder") and modes["vpn"]["status"] != "unavailable":
        return "vpn"
    return "relay"


def _remote_host(value: Optional[str], name: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty host name or IP address")
    host = value.strip()
    if is_loopback_host(host):
        raise ValueError(f"{name} must not be localhost or a loopback address for remote access")
    if host.startswith("[") and host.endswith("]") and ":" in host:
        host = host[1:-1]
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        labels = host.rstrip(".").split(".")
        if (len(host) > 254 or re.fullmatch(r"[0-9.]+", host)
                or any(not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label)
                       for label in labels)):
            raise ValueError(f"{name} must be a hostname or IP address without scheme, path or port") from None
        return host
    addr = getattr(addr, "ipv4_mapped", None) or addr
    if addr.is_unspecified or addr.is_multicast or addr.is_link_local or "%" in host:
        raise ValueError(f"{name} must be a usable remote unicast address")
    return str(addr)


def build_connect_report(
    config: Optional[SetupConfig] = None,
    *,
    probe_public_ip: bool = False,
    public_host: Optional[str] = None,
    vpn_host: Optional[str] = None,
    relay_host: Optional[str] = None,
    scenario: str = "auto",
    reveal: bool = False,
    fetcher: Optional[Callable[[str, float], str]] = None,
    local_addresses: Optional[Mapping[str, Sequence[str]]] = None,
    dependencies: Optional[Mapping[str, Optional[str]]] = None,
    timeout: float = 2.0,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Build a StreamKit Connect report without changing any system setting."""
    if scenario not in SCENARIOS:
        raise ValueError(f"scenario must be one of: {', '.join(SCENARIOS)}")
    if config is not None and not isinstance(config, SetupConfig):
        raise ValueError("config must be a SetupConfig or None")
    configured = config is not None
    effective = config or SetupConfig()
    public_host = _remote_host(public_host, "public_host")
    vpn_host = _remote_host(vpn_host, "vpn_host")
    relay_host = _remote_host(relay_host, "relay_host")

    addresses = dict(local_addresses) if local_addresses is not None else detect_local_addresses()
    if probe_public_ip:
        public = detect_public_ip(fetcher=fetcher, timeout=timeout)
    else:
        public = {
            "status": "not_checked",
            "address": None,
            "version": None,
            "source": None,
            "reason": "Public IP lookup is opt-in. Use --probe-public-ip to contact an IP echo service.",
        }
    nat = classify_nat(public.get("address"), addresses)
    deps: Dict[str, Any] = {}
    if dependencies is not None:
        for tool in ("mediamtx", "ffmpeg", "wg"):
            value = dependencies.get(tool)
            deps[tool] = {"status": "found" if value else "missing", "path": value or None}
    else:
        deps = {tool: check_dependency(tool) for tool in ("mediamtx", "ffmpeg", "wg")}

    lan_host = _private_address(addresses)
    modes: Dict[str, Dict[str, Any]] = {}

    # Local PC.
    local_urls = _local_encoder_urls(effective, reveal=reveal)
    if configured:
        modes["local"] = _mode(
            "local",
            "available",
            "Use this only for OBS or an encoder on this computer. A phone on mobile data cannot reach 127.0.0.1.",
            local_urls,
            host=local_urls["host"],
        )
    else:
        modes["local"] = _mode(
            "local",
            "needs_setup",
            "No saved setup yet. Run 'streamkit setup' first to create ingest paths and ports.",
            None,
        )

    # Local network / Wi-Fi.
    if not configured:
        modes["lan"] = _mode("lan", "needs_setup", "No saved setup yet. Run 'streamkit setup' first.", None)
    elif is_loopback_host(effective.listen_host):
        modes["lan"] = _mode(
            "lan", "needs_setup",
            "The relay listens on loopback only. Configure the LAN interface before using a phone.",
        )
    elif not lan_host:
        modes["lan"] = _mode(
            "lan",
            "unavailable",
            "No LAN IPv4 or IPv6 address was detected. Connect this computer to Wi-Fi or Ethernet.",
            None,
        )
    else:
        modes["lan"] = _mode(
            "lan",
            "available",
            f"Phone and this computer must be on the same network. Use {lan_host} in the encoder; router client isolation or guest Wi-Fi can block it.",
            _remote_encoder_urls(effective, lan_host, reveal=reveal),
            host=lan_host,
        )

    # Direct internet connection.
    direct_eligible_host = public_host or public.get("address")
    if not configured:
        modes["direct"] = _mode(
            "direct", "needs_setup", "No saved setup yet. Run 'streamkit setup' first.", None
        )
    elif public_host:
        modes["direct"] = _mode(
            "direct",
            "needs_setup",
            "Forward only TCP "
            f"{effective.rtmp_port} and UDP {effective.srt_port} on the router to this computer and allow them in the firewall. "
            "Then test from the phone on mobile data, not from this network.",
            _remote_encoder_urls(effective, public_host, reveal=reveal),
            host=public_host,
            public_host=public_host,
            requires_port_forward=True,
        )
    elif nat.get("suspected_cgnat"):
        modes["direct"] = _mode(
            "direct",
            "unavailable",
            "Carrier-grade NAT was detected. Incoming port forwarding will probably not work. "
            "Use IPv6 (if your provider offers it), WireGuard through a reachable endpoint or a self-hosted relay.",
            None,
        )
    elif public.get("status") == "ok":
        modes["direct"] = _mode(
            "direct",
            "needs_setup",
            "Public IP detected. Configure router port forwarding for only the ingest ports, allow them in the firewall, "
            "and use dynamic DNS if the public IP changes. Verify from mobile data.",
            _remote_encoder_urls(effective, direct_eligible_host, reveal=reveal),
            host=direct_eligible_host,
            public_host=direct_eligible_host,
            requires_port_forward=True,
        )
    else:
        modes["direct"] = _mode(
            "direct",
            "needs_setup",
            "Public reachability was not checked. Run with --probe-public-ip or pass --public-host with the "
            "address or dynamic DNS name your router forwards to this computer.",
            None,
        )

    # Secure VPN connection.
    vpn_dep = deps.get("wg", {"status": "missing"})
    if not configured:
        modes["vpn"] = _mode("vpn", "needs_setup", "No saved setup yet. Run 'streamkit setup' first.", None)
    elif vpn_host:
        modes["vpn"] = _mode(
            "vpn",
            "needs_setup",
            "Install a WireGuard app on the phone, import a per-device configuration and connect the VPN first. "
            "Streaming apps cannot start a system VPN by themselves.",
            _remote_encoder_urls(effective, vpn_host, reveal=reveal),
            host=vpn_host,
            requires_vpn_client=True,
        )
    else:
        reason = (
            "A VPN needs a reachable WireGuard endpoint (this computer with IPv6 or a forwarded WireGuard port, "
            "or a small relay). Pass --vpn-host with the address the phone reaches after connecting the VPN."
        )
        if nat.get("suspected_cgnat"):
            reason = (
                "This computer is probably behind CGNAT, so a WireGuard server running only here is not directly "
                "reachable. Use IPv6 if available, or run WireGuard on a reachable self-hosted relay."
            )
        if vpn_dep.get("status") != "found":
            reason += " The 'wg' tool was not found on PATH."
        modes["vpn"] = _mode(
            "vpn",
            "needs_setup",
            reason,
            None,
            requires_vpn_client=True,
        )

    # Optional self-hosted relay.
    if not configured:
        modes["relay"] = _mode("relay", "needs_setup", "No saved setup yet. Run 'streamkit setup' first.", None)
    elif relay_host:
        modes["relay"] = _mode(
            "relay",
            "needs_setup",
            "Send the stream from the phone to the relay, and pull or forward it on the home PC. Keep the dashboard off the public internet.",
            _remote_encoder_urls(effective, relay_host, reveal=reveal),
            host=relay_host,
        )
    else:
        modes["relay"] = _mode(
            "relay",
            "needs_setup",
            "Optional: use a small self-hosted relay (for example a low-cost VPS or a reachable home server) when "
            "direct connections or VPN are blocked. No relay is included automatically. Pass --relay-host when one is ready.",
            None,
        )

    if configured and is_loopback_host(effective.listen_host):
        for key in ("direct", "vpn"):
            modes[key] = _mode(key, "needs_setup", "The relay is bound to loopback only. Check the relay interface.")
    if scenario == "auto" and not modes["lan"]["encoder"] and not any((public_host, vpn_host, relay_host)):
        recommended = "local"
    else:
        recommended = _recommend(scenario, modes, nat) if configured or scenario == "remote" else "local"
    next_steps = _next_steps(recommended, modes[recommended], nat, public, configured)
    report: Dict[str, Any] = {
        "schema_version": 1,
        "generated_at": time.time() if now is None else float(now),
        "scenario": scenario,
        "configured": configured,
        "detected": {
            "local_addresses": {
                "ipv4": list(addresses.get("ipv4", [])),
                "ipv6": list(addresses.get("ipv6", [])),
            },
            "public_ip": public,
            "nat": nat,
            "dependencies": deps,
            "ports": check_ports(effective),
        },
        "modes": [modes[mode] for mode in CONNECT_MODES],
        "recommended": recommended,
        "next_steps": next_steps,
        "secrets_included": bool(reveal),
        "security": [
            "The StreamKit dashboard stays on 127.0.0.1 and is never exposed to the public internet by default.",
            "Open or forward only the ingest ports (RTMP TCP and SRT UDP) that the encoder needs.",
            "A VPN configuration or a streaming URL cannot start a system VPN automatically on Android or iOS. "
            "The phone needs a compatible VPN app and user permission.",
        ],
    }
    return report


def _next_steps(
    recommended: str,
    mode: Mapping[str, Any],
    nat: Mapping[str, Any],
    public: Mapping[str, Any],
    configured: bool,
) -> List[str]:
    steps: List[str] = []
    if not configured:
        return ["Run 'streamkit setup' (or the dashboard Setup page) and save the ingest settings."]
    if recommended == "local":
        steps.append("Use the local encoder URL only in OBS or an encoder on this computer.")
        steps.append("For a phone, choose the LAN, direct, VPN or relay mode.")
    elif recommended == "lan" and not mode.get("host"):
        steps.append(mode["reason"])
    elif recommended == "lan":
        steps.append(f"Connect the phone to the same Wi-Fi and enter the LAN encoder URL using {mode.get('host')}.")
        steps.append("Allow the ingest ports for private networks in the Windows firewall.")
    elif recommended == "direct":
        steps.append("Forward only the ingest ports on the router (TCP RTMP, UDP SRT) to this computer.")
        steps.append("Allow the same ports in the firewall for private networks.")
        steps.append("Set up dynamic DNS if your public IP changes, then test from mobile data.")
        if public.get("status") == "not_checked":
            steps.append("Run with --probe-public-ip to check the public address and CGNAT limits.")
    elif recommended == "vpn":
        steps.append("Generate per-device WireGuard credentials on a reachable endpoint and import them in the phone VPN app.")
        steps.append("Connect the VPN on the phone, then use the VPN encoder URL.")
    else:
        steps.append("Prepare a small self-hosted relay with a public address or IPv6, or use WireGuard on that relay.")
        steps.append("Use the relay encoder URL on the phone and keep the StreamKit dashboard local.")
    if nat.get("suspected_cgnat"):
        steps.append("CGNAT detected: direct port forwarding is usually not possible. Prefer IPv6, a VPN on a reachable endpoint or a relay.")
    if recommended in ("direct", "vpn", "relay"):
        steps.append("Before going live, test with a phone on a separate network.")
    return steps
