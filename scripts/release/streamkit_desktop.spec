# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the no-CLI StreamKit desktop app (Windows, Linux, macOS).

Build from the repository root:
    python -m PyInstaller --clean --noconfirm --distpath dist-desktop --workpath build/pyinstaller-desktop scripts/release/streamkit_desktop.spec

The desktop app starts the local dashboard and opens the browser. On Windows it
is built without a console window; on other platforms it is a normal executable
that is placed in StreamKit.app on macOS or launched directly on Linux.
"""

import sys
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parents[1]
_ICON = str(ROOT / "streamkit" / "web" / "favicon.ico") if sys.platform == "win32" else None

a = Analysis(
    [str(ROOT / "scripts" / "release" / "desktop_launcher.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[(str(ROOT / "streamkit" / "web"), "streamkit/web")],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="StreamKit",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_ICON,
)
