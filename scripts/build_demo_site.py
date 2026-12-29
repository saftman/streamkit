#!/usr/bin/env python3
"""Assemble the static GitHub Pages site and the synthetic interactive demo."""

from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
BASE_URL = "https://saftman.github.io/streamkit/"
PAGES: Dict[str, Dict[str, str]] = {
    "index": {
        "title": "StreamKit — Local IRL Streaming Dashboard for OBS and MediaMTX",
        "description": "StreamKit is a free, open-source, self-hosted IRL streaming toolkit. Monitor MediaMTX, test OBS and keep every stream key on your own machine.",
        "og_title": "StreamKit — Your PC. Your Stream. Your Rules.",
        "canonical": BASE_URL,
        "body_class": "home",
    },
    "features": {
        "title": "Features — StreamKit",
        "description": "Local dashboard, MediaMTX and ingest tools, OBS WebSocket 5 probing, BRB overlays, watchdog, recordings organizer, preset profiles and plugins.",
        "og_title": "StreamKit features — one honest local toolkit",
        "canonical": BASE_URL + "features.html",
        "body_class": "page-features",
    },
    "downloads": {
        "title": "Downloads — StreamKit v1.0.0",
        "description": "Download StreamKit desktop and portable builds for Windows x64, Linux x64 and macOS arm64, or install from source with Python 3.9+.",
        "og_title": "Download StreamKit",
        "canonical": BASE_URL + "downloads.html",
        "body_class": "page-downloads",
    },
    "getting-started": {
        "title": "Getting Started — StreamKit",
        "description": "Start StreamKit locally, run a test stream without a streaming account and connect OBS and MediaMTX.",
        "og_title": "Getting started with StreamKit",
        "canonical": BASE_URL + "getting-started.html",
        "body_class": "page-getting-started",
    },
    "docs": {
        "title": "Documentation — StreamKit",
        "description": "Search StreamKit guides and references: setup, MediaMTX, SRT, OBS, overlays, API, CLI tools, hosting and troubleshooting.",
        "og_title": "StreamKit documentation",
        "canonical": BASE_URL + "docs.html",
        "body_class": "page-docs",
    },
    "contributors": {
        "title": "Contributors & Community — StreamKit",
        "description": "Meet the real GitHub contributors behind StreamKit, see verified merged pull request counts and learn how to contribute.",
        "og_title": "StreamKit contributors",
        "canonical": BASE_URL + "contributors.html",
        "body_class": "page-contributors",
    },
    "changelog": {
        "title": "Changelog — StreamKit",
        "description": "StreamKit v1.0.0 stable release and features merged after v1.0.0, with links to release notes and verification records.",
        "og_title": "StreamKit changelog",
        "canonical": BASE_URL + "changelog.html",
        "body_class": "page-changelog",
    },
    "roadmap": {
        "title": "Roadmap — StreamKit",
        "description": "What works today and what comes next for StreamKit: Plug & Play, Connect, Reliability and the complete IRL toolkit.",
        "og_title": "StreamKit roadmap",
        "canonical": BASE_URL + "roadmap.html",
        "body_class": "page-roadmap",
    },
    "faq": {
        "title": "FAQ — StreamKit",
        "description": "Answers about StreamKit privacy, local testing, OBS scene switching, remote access, platforms and contributing.",
        "og_title": "StreamKit FAQ",
        "canonical": BASE_URL + "faq.html",
        "body_class": "page-faq",
    },
    "404": {
        "title": "Page not found — StreamKit",
        "description": "The requested StreamKit page could not be found.",
        "og_title": "StreamKit — Page not found",
        "canonical": BASE_URL,
        "body_class": "page-404",
    },
}
IMAGE_COPIES = {
    "docs/screenshots/dashboard-desktop.png": "dashboard.png",
    "docs/screenshots/dashboard-mobile.png": "assets/img/dashboard-mobile.png",
    "docs/screenshots/dashboard-desktop.png#img": "assets/img/dashboard-desktop.png",
    "docs/screenshots/live-control-desktop.png": "assets/img/live-control.png",
    "docs/screenshots/obs-control-desktop.png": "assets/img/obs-control.png",
    "docs/screenshots/setup-wizard-desktop.png": "assets/img/setup-wizard.png",
    "docs/screenshots/settings-desktop.png": "assets/img/settings.png",
    "docs/assets/architecture.svg": "assets/img/architecture.svg",
    "docs/assets/social-preview.png": "preview.png",
    "streamkit/web/streamkit-logo.svg": "streamkit-logo.svg",
    "streamkit/web/favicon.svg": "favicon.svg",
}


def _avatar_size(url: str, size: int = 108) -> str:
    if url.startswith("https://github.com/") and url.endswith(".png"):
        return url + f"?size={size}"
    return url + ("&" if "?" in url else "?") + f"s={size}"


def _card(person: Dict[str, Any]) -> str:
    login = html.escape(str(person.get("login") or "unknown"))
    role = html.escape(str(person.get("role") or "Contributor"))
    role_class = "role-founder" if person.get("is_founder") else "role-designer" if person.get("is_lead_designer") else ""
    avatar = html.escape(_avatar_size(str(person.get("avatar_url") or "")), quote=True)
    profile = html.escape(str(person.get("profile_url") or ""), quote=True)
    prs = int(person.get("merged_prs") or 0)
    contributions = int(person.get("contributions") or 0)
    issues = int(person.get("issues_patched") or 0)
    nums = [
        f"<span>{prs} merged {'PR' if prs == 1 else 'PRs'}</span>",
        f"<span>{contributions} contribution{'s' if contributions != 1 else ''}</span>",
    ]
    if issues:
        nums.append(f"<span>{issues} issue{'s' if issues != 1 else ''} patched</span>")
    recent = []
    for pull in person.get("recent_prs") or []:
        url = html.escape(str(pull.get("url") or ""), quote=True)
        number = html.escape(str(pull.get("number") or ""))
        title = html.escape(str(pull.get("title") or ""), quote=True)
        recent.append(f'<a href="{url}" title="{title}">#{number}</a>')
    recent_html = (
        f'<p class="prs">Recent merged PRs: {" · ".join(recent)}</p>' if recent else ""
    )
    return (
        '<article class="contributor-card reveal is-visible">'
        f'<img src="{avatar}" width="54" height="54" alt="" loading="lazy" decoding="async">'
        '<div class="who">'
        f'<h3><a href="{profile}" rel="noopener">{login}</a></h3>'
        f'<span class="role {role_class}">{role}</span>'
        f'<div class="nums">{"".join(nums)}</div>'
        f"{recent_html}"
        "</div></article>"
    )


def _site_placeholders(data: Dict[str, Any]) -> Dict[str, str]:
    contributors: List[Dict[str, Any]] = [
        person for person in data.get("contributors") or [] if not person.get("is_bot")
    ]
    totals = data.get("totals") or {}
    repo = data.get("repository") or {}
    avatars = "".join(
        f'<a href="{html.escape(str(p.get("profile_url") or ""), quote=True)}" title="{html.escape(str(p.get("login") or ""), quote=True)}">'
        f'<img src="{html.escape(_avatar_size(str(p.get("avatar_url") or ""), 84), quote=True)}" width="42" height="42" alt="{html.escape(str(p.get("login") or ""), quote=True)}" loading="lazy" decoding="async"></a>'
        for p in contributors[:8]
    )
    safe_json = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return {
        "stat_contributors": html.escape(str(totals.get("contributors", len(contributors)))),
        "stat_merged_prs": html.escape(str(totals.get("merged_prs", 0))),
        "stat_issues_patched": html.escape(str(totals.get("issues_patched", 0))),
        "stat_stars": html.escape(str(totals.get("stars", repo.get("stars", 0)))),
        "contributors_updated": html.escape(str(data.get("updated_at") or "unknown")),
        "contributor_avatars": avatars,
        "contributor_cards": "\n".join(_card(person) for person in contributors),
        "contributors_json": safe_json,
    }


def _checksum_placeholders(site: Path) -> Dict[str, str]:
    path = site / "data" / "checksums.json"
    if not path.is_file():
        raise SystemExit(f"missing site checksum data: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise SystemExit("site checksum data must contain a non-empty files map")
    clean: Dict[str, str] = {}
    for name, digest in sorted(files.items()):
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or ".." in name
        ):
            raise SystemExit(f"invalid checksum filename: {name!r}")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            raise SystemExit(f"invalid sha256 digest for {name}")
        clean[name] = digest.lower()
    payload = {
        "release": str(data.get("release") or ""),
        "source_url": str(data.get("source_url") or ""),
        "files": clean,
    }
    safe_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return {"checksums_json": safe_json, "checksums_count": str(len(clean))}


def _json_ld(page: str) -> str:
    if page != "index":
        return ""
    payload = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "StreamKit",
        "description": "Open-source local IRL streaming dashboard for OBS Studio and MediaMTX.",
        "url": BASE_URL,
        "sameAs": "https://github.com/saftman/streamkit",
        "applicationCategory": "MultimediaApplication",
        "operatingSystem": "Windows, macOS, Linux",
        "isAccessibleForFree": True,
        "license": "https://github.com/saftman/streamkit/blob/main/LICENSE",
        "downloadUrl": "https://github.com/saftman/streamkit/releases",
        "screenshot": BASE_URL + "dashboard.png",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
    }
    return '<script type="application/ld+json">' + json.dumps(payload) + "</script>"


def _copy_file(source: Path, destination: Path) -> None:
    if not source.is_file():
        raise SystemExit(f"expected site asset not found: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def _build_demo(output: Path) -> None:
    site = ROOT / "site"
    web = ROOT / "streamkit" / "web"
    demo_assets = site / "demo"
    demo_out = output / "demo"
    demo_out.mkdir()
    for item in sorted(web.iterdir()):
        if item.is_file():
            shutil.copy2(item, demo_out / item.name)
    for name in ("demo.css", "demo-data.js", "demo-shim.js"):
        shutil.copy2(demo_assets / name, demo_out / name)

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
    html_text = index_path.read_text(encoding="utf-8")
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
        if old not in html_text:
            raise SystemExit(f"expected demo markup not found in streamkit/web/index.html: {old}")
        html_text = html_text.replace(old, new, 1)
    index_path.write_text(html_text, encoding="utf-8")


def build(output: Path) -> None:
    site = ROOT / "site"
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    template = (site / "template.html").read_text(encoding="utf-8")
    data_path = site / "data" / "contributors.json"
    if not data_path.is_file():
        raise SystemExit(f"missing site data: {data_path}")
    data = json.loads(data_path.read_text(encoding="utf-8"))
    placeholders = _site_placeholders(data)
    placeholders.update(_checksum_placeholders(site))

    for page, meta in PAGES.items():
        fragment_path = site / "pages" / f"{page}.html"
        if not fragment_path.is_file():
            raise SystemExit(f"missing page fragment: {fragment_path}")
        body = fragment_path.read_text(encoding="utf-8")
        for key, value in placeholders.items():
            body = body.replace("{{" + key + "}}", value)
        rendered = template
        replacements = {
            "title": html.escape(meta["title"]),
            "description": html.escape(meta["description"], quote=True),
            "og_title": html.escape(meta["og_title"], quote=True),
            "canonical": html.escape(meta["canonical"], quote=True),
            "body_class": html.escape(meta["body_class"], quote=True),
            "json_ld": _json_ld(page),
            "page_scripts": (
                '<script src="assets/js/verify.js" defer></script>'
                if page == "downloads"
                else ""
            ),
            "body": body,
        }
        for key, value in replacements.items():
            rendered = rendered.replace("{{" + key + "}}", value)
        _write_text(output / f"{page}.html", rendered)

    for source in sorted((site / "assets").rglob("*")):
        if source.is_file():
            destination = output / "assets" / source.relative_to(site / "assets")
            _copy_file(source, destination)
    for source in sorted((site / "data").rglob("*")):
        if source.is_file():
            destination = output / "data" / source.relative_to(site / "data")
            _copy_file(source, destination)
    for source_name, destination_name in IMAGE_COPIES.items():
        source_name = source_name.split("#", 1)[0]
        _copy_file(ROOT / source_name, output / destination_name)

    shutil.copy2(site / "llms.txt", output / "llms.txt")
    urls = [BASE_URL] + [
        BASE_URL + f"{page}.html" for page in PAGES if page not in ("index", "404")
    ] + [BASE_URL + "demo/"]
    sitemap = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"  <url><loc>{url}</loc></url>\n" for url in urls)
        + "</urlset>\n"
    )
    _write_text(output / "sitemap.xml", sitemap)
    _build_demo(output)


def main(argv: List[str]) -> int:
    output = Path(argv[1]) if len(argv) > 1 else ROOT / "_site"
    build(output)
    print(f"Built static site: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
