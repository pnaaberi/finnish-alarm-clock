#!/usr/bin/env python3
"""KDE Plasma tray & Constructivist Dark Mode UI entrypoint."""

from __future__ import annotations

from pathlib import Path
import sys

_SRC = Path(__file__).resolve().parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from finnish_alarm.ui.tray import main

if __name__ == "__main__":
    raise SystemExit(main())
