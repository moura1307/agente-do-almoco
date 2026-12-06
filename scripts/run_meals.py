#!/usr/bin/env python3
"""Convenience launcher for meal_bot.cli without requiring PYTHONPATH."""

from __future__ import annotations

import sys
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from meal_bot.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
