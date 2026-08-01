#!/usr/bin/env python3
"""KODFC release artifact checksum and package-layout verifier entry point."""

from __future__ import annotations

import sys
from importlib import import_module
from pathlib import Path

_SOURCE_ROOT = Path(__file__).resolve(strict=True).parents[1] / "src"
if (_SOURCE_ROOT / "kodfc" / "release_artifacts.py").is_file():
    sys.path.insert(0, str(_SOURCE_ROOT))

main = import_module("kodfc.release_artifacts").main


if __name__ == "__main__":
    raise SystemExit(main())
