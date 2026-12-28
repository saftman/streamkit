#!/usr/bin/env python3
"""Assemble the static GitHub Pages site and the synthetic interactive demo."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build(output: Path) -> None:
    site = ROOT / "site"
    web = ROOT / "streamkit" / "web"
    demo_assets = site / "demo"

    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    for name in ("index.html", "style.css", "sitemap.xml", "llms.txt"):
        shutil.copy2(site / name, output / name)
    shutil.copy2(ROOT / "docs" / "assets" / "social-preview.png", output / "preview.png")
    shutil.copy2(ROOT / "docs" / "screenshots" / "dashboard-desktop.png", output / "dashboard.png")
    for name in ("favicon.svg", "streamkit-logo.svg"):
        shutil.copy2(web / name, output / name)

    # The demo reuses the real dashboard frontend from streamkit/web/.
    demo_out = output / "demo"
    demo_out.mkdir()
    for item in sorted(web.iterdir()):
        if item.is_file():
            shutil.copy2(item, demo_out / item.name)
    for name in ("demo.css", "demo-data.js", "demo-shim.js"):
        shutil.copy2(demo_assets / name, demo_out / name)

    # The demo shim redirects the app's root-absolute overlay URL to this copy.
    # Make the overlay script path relative so it works under a Pages subpath.
    overlay_path = demo_out / "connection-overlay.html"
    overlay_html = overlay_path.read_text(encoding="utf-8")
    old_script = '<script src="/connection-overlay.js" defer></script>'
    if old_script not in overlay_html:
        raise SystemExit("expected overlay script tag not found in connection-overlay.html")
    overlay_path.write_text(
        overlay_html.replace(old_script, '<script src="connection-overlay.js" defer></script>', 1),
        encoding="utf-8",
    )

    index_path = demo_out / "index.html"
    html = index_path.read_text(encoding="utf-8")
    replacements = [
        (
            "<title>StreamKit — Broadcast Dashboard</title>",
            "<title>StreamKit interactive demo — synthetic data</title>",
        ),
        (
            '  <meta name="theme-color" content="#0b0e12">',
            '  <meta name="theme-color" content="#0b0e12">\n'
            '  <meta name="description" content="Interactive StreamKit dashboard demo with synthetic stream data. No install, server or credentials are used.">',
        ),
        (
            '<link rel="stylesheet" href="styles.css">',
            '<link rel="stylesheet" href="styles.css">\n  <link rel="stylesheet" href="demo.css">',
        ),
        (
            '<script src="app.js"></script>',
            '<script src="demo-data.js"></script>\n<script src="demo-shim.js"></script>\n<script src="app.js"></script>',
        ),
    ]
    for old, new in replacements:
        if old not in html:
            raise SystemExit(f"expected demo markup not found in streamkit/web/index.html: {old}")
        html = html.replace(old, new, 1)
    index_path.write_text(html, encoding="utf-8")


def main(argv: list[str]) -> int:
    output = Path(argv[1]) if len(argv) > 1 else ROOT / "_site"
    build(output)
    print(f"Built static site: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
