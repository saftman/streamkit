"""Local port and network probing helpers (stdlib only).

Used by the desktop launcher and StreamKit Connect. All checks are local
socket checks unless a caller explicitly asks for a public-IP lookup.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import os
import socket
from typing import Any, Dict, List, Optional, Tuple
from urllib import request as urllib_request
from urllib.error import URLError

_EXCLUSIVE_ADDR = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)


def _exclusive_socket(family: int, socktype: int) -> socket.socket:
    sock = socket.socket(family, socktype)
    if os.name == "nt" and _EXCLUSIVE_ADDR is not None:
        try:
            sock.setsockopt(socket.SOL_SOCKET, _EXCLUSIVE_ADDR, 1)
        except OSError:
            sock.close()
            raise
    return sock


def _validate_port(port: int, name: str = "port") -> int:
    if isinstance(port, bool) or not isinstance(port, int):
        raise ValueError(f"{name} must be an integer")
    if not 1 <= port <= 65535:
        raise ValueError(f"{name} must be between 1 and 65535")
    return port


def port_is_free(host: str, port: int, *, kind: str = "tcp") -> bool:
    """Return True when StreamKit can bind ``host:port`` exclusively.

    On Windows the socket uses SO_EXCLUSIVEADDRUSE so a port owned by another
    process (for example OSSForge on 8765) can never appear free.
    """
    _validate_port(port)
    if kind not in ("tcp", "udp"):
        raise ValueError("kind must be 'tcp' or 'udp'")
    socktype = socket.SOCK_STREAM if kind == "tcp" else socket.SOCK_DGRAM
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    if not host or host == "localhost":
        host = "127.0.0.1"
    try:
        with _exclusive_socket(family, socktype) as sock:
            sock.bind((host, port))
            if kind == "tcp":
                sock.listen(1)
            return True
    except OSError:
        return False


PORT_ATTEMPTS = 11


def candidate_ports(preferred: int = 8765, attempts: int = PORT_ATTEMPTS) -> List[int]:
    """Return ports to try in order, ending with an ephemeral port (0)."""
    try:
        start = int(preferred)
    except (TypeError, ValueError):
        return [0]
    if start == 0:
        return [0]
    if start < 0 or start > 65535:
        return [0]
    ports = list(range(start, min(65536, start + max(1, attempts))))
    ports.append(0)
    return ports


def probe_http_json(url: str, *, timeout: float = 1.0) -> Optional[Dict[str, Any]]:
    """Read loopback health directly, without proxies or redirects."""
    from urllib.parse import urlsplit

    try:
        target = urlsplit(url)
        if target.scheme != "http" or target.hostname not in ("127.0.0.1", "::1", "localhost"):
            return None
        client = http.client.HTTPConnection(target.hostname, target.port, timeout=timeout)
        try:
            client.request("GET", target.path, headers={"Accept": "application/json"})
            with client.getresponse() as response:
                if response.status != 200:
                    return None
                payload = json.loads(response.read(65536))
        finally:
            client.close()
    except (http.client.HTTPException, OSError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def is_loopback_host(host: str) -> bool:
    """Return True when ``host`` only points to this computer."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host must be a non-empty string")
    cleaned = host.strip().strip("[]").lower().rstrip(".")
    if cleaned in ("localhost", "localhost.localdomain") or cleaned.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(cleaned.split("%")[0])
    except ValueError:
        try:
            # The OS also accepts abbreviated IPv4 forms such as 127.1.
            address = ipaddress.ip_address(socket.inet_aton(cleaned))
        except OSError:
            return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def detect_local_addresses() -> Dict[str, List[str]]:
    """Detect usable local IPv4 and IPv6 addresses without sending packets."""
    ipv4 = set()
    ipv6 = set()

    def add(value: str) -> None:
        try:
            address = ipaddress.ip_address(str(value).split("%")[0])
        except ValueError:
            return
        if (
            address.is_loopback
            or address.is_link_local
            or address.is_unspecified
            or address.is_multicast
        ):
            return
        (ipv6 if address.version == 6 else ipv4).add(str(address))

    try:
        for info in socket.getaddrinfo(socket.gethostname(), None):
            add(info[4][0])
    except OSError:
        pass

    # A UDP connect() only selects the outbound interface; it sends no packets.
    for family, target in (
        (socket.AF_INET, ("192.0.2.1", 9)),
        (socket.AF_INET6, ("2001:db8::1", 9)),
    ):
        sock = None
        try:
            sock = socket.socket(family, socket.SOCK_DGRAM)
            sock.connect(target)
            add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            if sock is not None:
                sock.close()

    def sort_key(value: str) -> Tuple[int, int]:
        address = ipaddress.ip_address(value)
        return (0 if address.is_private else 1, int(address))

    return {
        "ipv4": sorted(ipv4, key=sort_key),
        "ipv6": sorted(ipv6, key=sort_key),
    }


def _default_ip_fetcher(url: str, timeout: float) -> str:
    req = urllib_request.Request(url, headers={"User-Agent": "StreamKit-Connect/1.0", "Accept": "text/plain"})
    with urllib_request.urlopen(req, timeout=timeout) as response:
        return response.read(64).decode("ascii", "replace").strip()


def _is_echo_address(address: ipaddress._BaseAddress) -> bool:
    """Accept global addresses and the CGNAT shared range for detection."""
    if address.is_multicast or address.is_unspecified:
        return False
    if address.is_global:
        return True
    return address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10")


def detect_public_ip(
    *,
    providers: Optional[List[str]] = None,
    timeout: float = 2.0,
    fetcher: Any = None,
) -> Dict[str, Any]:
    """Look up the public IP by contacting an IP echo service (opt-in).

    No account, token or configuration data is sent. The caller must ask the
    user before running this because it contacts an external service.
    """
    urls = providers or ["https://api.ipify.org", "https://ifconfig.me/ip"]
    fetch = fetcher or _default_ip_fetcher
    errors: List[str] = []
    for url in urls:
        try:
            raw = fetch(url, timeout)
        except (URLError, OSError, ValueError) as exc:
            errors.append(f"{url}: {type(exc).__name__}")
            continue
        if not isinstance(raw, str):
            errors.append(f"{url}: invalid response")
            continue
        try:
            address = ipaddress.ip_address(raw.strip())
        except ValueError:
            errors.append(f"{url}: invalid IP response")
            continue
        if not _is_echo_address(address):
            errors.append(f"{url}: non-public address")
            continue
        return {"status": "ok", "address": str(address), "version": address.version, "source": url}
    reason = "No IP echo service returned a public address."
    if errors:
        reason = "No IP echo service returned a public address (" + "; ".join(errors[:2]) + ")."
    return {"status": "unavailable", "address": None, "version": None, "source": None, "reason": reason, "errors": errors}
