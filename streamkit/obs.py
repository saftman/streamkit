"""OBS helpers: obs-websocket 5 Identify payloads and BRB scene collections."""

from __future__ import annotations

import base64
import hashlib
from typing import Optional


def ws_url(host: str, port: int = 4455, tls: bool = False) -> str:
    """Build the obs-websocket URL for an OBS instance."""
    if not host or not host.strip():
        raise ValueError("host is empty")
    if not 1 <= port <= 65535:
        raise ValueError("invalid port")
    host = host.strip()
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
        host = f"[{host}]"
    return f"{'wss' if tls else 'ws'}://{host}:{port}"


def auth_string(password: str, salt: str, challenge: str) -> str:
    """Compute the obs-websocket 5 authentication string."""
    secret = base64.b64encode(hashlib.sha256((password + salt).encode()).digest()).decode()
    return base64.b64encode(hashlib.sha256((secret + challenge).encode()).digest()).decode()


def identify_payload(
    hello: dict,
    password: Optional[str] = None,
    event_subscriptions: Optional[int] = None,
    rpc_version: int = 1,
) -> dict:
    """Build the Identify message (op 1) from the Hello message (op 0).

    ``hello`` is the ``d`` object of the Hello message. When it contains an
    ``authentication`` object with ``challenge`` and ``salt``, a password is
    required; otherwise no authentication block is sent.
    """
    if not hello or "rpcVersion" not in hello:
        raise ValueError("hello must contain rpcVersion")
    d = {"rpcVersion": rpc_version}
    if event_subscriptions is not None:
        if event_subscriptions < 0:
            raise ValueError("event_subscriptions must not be negative")
        d["eventSubscriptions"] = event_subscriptions
    auth = hello.get("authentication")
    if auth is not None:
        if not isinstance(auth, dict) or not auth.get("salt") or not auth.get("challenge"):
            raise ValueError("hello authentication must contain salt and challenge")
        if not password:
            raise ValueError("hello requires authentication but no password was given")
        d["authentication"] = auth_string(password, str(auth["salt"]), str(auth["challenge"]))
    elif password:
        raise ValueError("password given but hello does not request authentication")
    return {"op": 1, "d": d}


def brb_scene_collection(
    text: str = "Be right back",
    image_path: Optional[str] = None,
    live_scene: str = "Live",
    brb_scene: str = "BRB",
    text_source_id: str = "text_gdiplus_v2",
) -> dict:
    """Build a minimal OBS scene collection with a Live and a BRB scene.

    The BRB scene contains a text source and, when ``image_path`` is given,
    an image source. OBS keeps a scene's items in ``settings.items``; the
    returned dict uses that layout, so it can be saved as ``.json`` and
    imported through OBS: Scene Collection -> Import.

    ``text_source_id`` defaults to ``text_gdiplus_v2`` (OBS on Windows). On
    macOS and Linux pass ``text_ft2_source_v2`` so OBS can load the text source.
    """
    # Validate live_scene is non-empty and not whitespace-only
    if not live_scene.strip():
        raise ValueError("live_scene must not be empty or whitespace-only")
    # Validate brb_scene is non-empty and not whitespace-only
    if not brb_scene.strip():
        raise ValueError("brb_scene must not be empty or whitespace-only")
    # Validate live_scene and brb_scene are not the same
    if live_scene == brb_scene:
        raise ValueError("live_scene and brb_scene must have different names")
    # Validate scene names do not collide with BRB Text/BRB Image source names
    brb_source_names = {"BRB Text", "BRB Image"}
    if live_scene in brb_source_names:
        raise ValueError(
            f"live_scene must not have the same name as a BRB source: {live_scene}"
        )
    if brb_scene in brb_source_names:
        raise ValueError(
            f"brb_scene must not have the same name as a BRB source: {brb_scene}"
        )
    if not text.strip() and not image_path:
        raise ValueError("BRB needs text or an image")
    sources = []
    items = []
    if text:
        sources.append({
            "name": "BRB Text",
            "id": text_source_id,
            "settings": {"text": text, "font": {"face": "Arial", "size": 72}},
        })
        items.append({"name": "BRB Text", "sourceName": "BRB Text", "visible": True})
    if image_path:
        sources.append({
            "name": "BRB Image",
            "id": "image_source",
            "settings": {"file": image_path},
        })
        items.append({"name": "BRB Image", "sourceName": "BRB Image", "visible": True})

    for index, item in enumerate(items, start=1):
        item["id"] = index
        item["pos"] = {"x": 0.0, "y": 0.0}
        item["scale"] = {"x": 1.0, "y": 1.0}
        item["rot"] = 0.0

    return {
        "current_scene": live_scene,
        "current_program_scene": live_scene,
        "scene_order": [{"name": live_scene}, {"name": brb_scene}],
        "sources": [
            {"name": live_scene, "id": "scene", "settings": {"id_counter": 1, "items": []}},
            {
                "name": brb_scene,
                "id": "scene",
                "settings": {"id_counter": len(items) + 1, "items": items},
            },
            *sources,
        ],
    }
