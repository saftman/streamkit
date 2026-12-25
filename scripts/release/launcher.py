"""Entry point used by PyInstaller builds of the streamkit CLI."""

from streamkit.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
