"""Self-contained HTML overlays for an OBS Browser Source."""

from html import escape
from typing import Optional


OVERLAYS = {
    "brb": ("Intermission", "Be right back", "#a9e9bd"),
    "offline": ("Stream ended", "Stream offline", "#cdbafa"),
    "lowbitrate": ("Connection", "Low Bitrate", "#ffcb91"),
}
BACKGROUNDS = {"dark": "#10131c", "transparent": "transparent"}
MAX_OVERLAY_TEXT = 100


def render_overlay(kind: str, text: Optional[str] = None, background: Optional[str] = None) -> str:
    if not isinstance(kind, str) or kind not in OVERLAYS:
        raise ValueError("Choose a BRB, offline or low-bitrate overlay.")
    if background is None:
        background = "transparent" if kind == "lowbitrate" else "dark"
    if not isinstance(background, str) or background not in BACKGROUNDS:
        raise ValueError("Choose a dark or transparent background.")
    if text is not None and (not isinstance(text, str) or len(text) > MAX_OVERLAY_TEXT):
        raise ValueError(f"Overlay text must be at most {MAX_OVERLAY_TEXT} characters.")

    label, default_text, accent = OVERLAYS[kind]
    headline = escape(text.strip() or default_text) if text is not None else default_text
    if kind == "lowbitrate":
        return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Low Bitrate | StreamKit Overlay</title>
<style>
  body {{ margin: 0; background: {BACKGROUNDS[background]}; }}
  h1 {{ position: absolute; bottom: 7.5%; left: 5%; width: 90%; margin: 0;
        text-align: center; overflow-wrap: anywhere; color: white;
        font: bold max(10px, 4vmin)/1.15 Arial, Helvetica, sans-serif;
        -webkit-text-stroke: .095em black; paint-order: stroke fill;
        text-shadow: 0 .055em .08em black; }}
</style></head>
<body><h1>{headline}</h1></body></html>
"""
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{label} | StreamKit Overlay</title>
<style>
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
          padding: 6vmin; background: {BACKGROUNDS[background]}; color: #f4f4fa;
          font: 1rem system-ui, sans-serif; }}
  main {{ width: min(100%, 112vmin); padding: 6vmin; border: 1px solid #536275;
          border-radius: 2.8vmin; background: #171d29; text-align: center;
          box-shadow: 0 2vmin 8vmin #080b14a0; }}
  p {{ color: {accent}; margin: 0 0 2vmin; font-size: clamp(11px, 2.7vmin, 32px);
       font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; }}
  h1 {{ font-size: clamp(15px, 8vmin, 100px); line-height: 1.08; margin: 0;
        overflow-wrap: anywhere; text-wrap: balance; }}
</style>
</head>
<body>
  <main><p>{label}</p><h1>{headline}</h1></main>
</body>
</html>
"""
