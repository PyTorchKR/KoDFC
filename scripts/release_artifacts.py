#!/usr/bin/env python3
"""KODFC release artifact checksum and package-layout verifier entry point."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_MODULE_PATH = Path(__file__).resolve(strict=True).parents[1] / "src/kodfc/release_artifacts.py"
_SPEC = importlib.util.spec_from_file_location("_kodfc_release_artifacts", _MODULE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise RuntimeError("release artifact 검증 모듈을 안전한 source 상대경로에서 찾지 못했습니다")
_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

main = _MODULE.main


if __name__ == "__main__":
    raise SystemExit(main())
