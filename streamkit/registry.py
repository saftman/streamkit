"""Simple tool registry for streamkit.

This module provides a lightweight registry so built-in and external tools can be
registered and discovered consistently.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Dict, Mapping, Optional


@dataclass(frozen=True)
class ToolInfo:
    """Metadata for a registered tool."""

    name: str
    module: str
    category: str = "uncategorized"
    description: str = ""


# Internal registry storage. Kept private to prevent accidental external mutation.
_TOOL_REGISTRY: Dict[str, ToolInfo] = {}

# Read-only live view for backwards compatibility / inspection.
TOOL_REGISTRY: Mapping[str, ToolInfo] = MappingProxyType(_TOOL_REGISTRY)


def register_tool(
    name: str,
    module_path: str,
    category: str = "uncategorized",
    description: str = "",
    *,
    overwrite: bool = False,
) -> ToolInfo:
    """Register a tool in the registry.

    Args:
        name: Unique tool name.
        module_path: Import path or module identifier for the tool.
        category: Tool category (e.g. "obs", "network", "audio").
        description: Short human-readable description.
        overwrite: If False (default), raises ValueError when name already exists.

    Returns:
        The registered ToolInfo.

    Raises:
        ValueError: If name is empty/invalid or already registered (and overwrite is False).
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("tool name must be a non-empty string")
    if not isinstance(module_path, str) or not module_path.strip():
        raise ValueError("module_path must be a non-empty string")
    if not isinstance(category, str) or not category.strip():
        raise ValueError("category must be a non-empty string")
    if not isinstance(description, str):
        raise ValueError("description must be a string")

    key = name.strip()
    if key in _TOOL_REGISTRY and not overwrite:
        raise ValueError(f"tool '{key}' is already registered")

    info = ToolInfo(
        name=key,
        module=module_path.strip(),
        category=category.strip(),
        description=description.strip(),
    )
    _TOOL_REGISTRY[key] = info
    return info


def get_tool(name: str) -> Optional[ToolInfo]:
    """Get tool metadata by name, or None if not found."""
    if not isinstance(name, str):
        return None
    return _TOOL_REGISTRY.get(name.strip())


def list_tools() -> Dict[str, ToolInfo]:
    """Return a copy of all registered tools."""
    return dict(_TOOL_REGISTRY)


def list_tools_by_category(category: str) -> Dict[str, ToolInfo]:
    """Return tools in the given category."""
    if not isinstance(category, str):
        return {}
    cat = category.strip()
    return {name: info for name, info in _TOOL_REGISTRY.items() if info.category == cat}


def unregister_tool(name: str) -> bool:
    """Remove a tool from the registry. Returns True if removed."""
    if not isinstance(name, str):
        return False
    key = name.strip()
    if key in _TOOL_REGISTRY:
        del _TOOL_REGISTRY[key]
        return True
    return False


def clear_registry() -> None:
    """Clear all registered tools (primarily for tests)."""
    _TOOL_REGISTRY.clear()
