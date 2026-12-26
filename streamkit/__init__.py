"""streamkit: offline helpers for IRL streaming and OBS workflows."""

from .registry import (
    TOOL_REGISTRY,
    ToolInfo,
    clear_registry,
    get_tool,
    list_tools,
    list_tools_by_category,
    register_tool,
    unregister_tool,
)

# Single source of truth for the package version (read by setuptools).
# PEP 440 version for release tag v0.3.0-alpha. Use scripts/release/release_meta.py
# to map release tags to PEP 440 versions.
__version__ = "0.3.0a0"

__all__ = [
    "__version__",
    "ToolInfo",
    "TOOL_REGISTRY",
    "register_tool",
    "get_tool",
    "list_tools",
    "list_tools_by_category",
    "unregister_tool",
    "clear_registry",
]
