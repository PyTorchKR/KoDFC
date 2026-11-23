"""Claude Desktop 확장 묶음(.mcpb)을 만든다.

``integrations/claude-desktop``의 manifest와 실행 스크립트를 zip으로 묶는다. 의존성은 넣지
않으며, 확장은 사용자가 고른 KoDFC 저장소의 ``.venv``로 서버를 실행한다.
``--kodfc-root``·``--catalog-path``를 주면 그 값을 설정 기본값으로 넣어 이 컴퓨터에서
설치 화면의 입력을 줄인다. 이렇게 만든 파일에는 절대경로가 들어가므로 공유하지 않는다.
"""

from __future__ import annotations

import argparse
import json
import sys
import zipfile
from collections.abc import Sequence
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "integrations" / "claude-desktop"
LAUNCHER = "server/launch.sh"
# 같은 입력이면 같은 파일이 나오도록 zip 항목 시각을 고정한다.
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def build(output: Path, *, kodfc_root: str | None = None, catalog_path: str | None = None) -> None:
    """``output``에 .mcpb를 쓴다. 이미 있는 파일은 덮어쓰지 않는다."""

    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    for key, value in (("kodfc_root", kodfc_root), ("catalog_path", catalog_path)):
        if value is not None:
            if not Path(value).is_absolute():
                raise ValueError(f"{key} 기본값은 절대경로여야 합니다.")
            manifest["user_config"][key]["default"] = value
    launcher = (SOURCE / LAUNCHER).read_bytes()
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as bundle:
        _write(
            bundle,
            "manifest.json",
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode(),
            0o644,
        )
        _write(bundle, LAUNCHER, launcher, 0o755)


def _write(bundle: zipfile.ZipFile, name: str, data: bytes, mode: int) -> None:
    info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
    info.external_attr = (0o100000 | mode) << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    bundle.writestr(info, data)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Claude Desktop 확장(.mcpb)을 만듭니다.")
    parser.add_argument("--output", type=Path, required=True, help="새로 만들 .mcpb 파일")
    parser.add_argument("--kodfc-root", help="설정 기본값으로 넣을 KoDFC 저장소 절대경로")
    parser.add_argument("--catalog-path", help="설정 기본값으로 넣을 수집 색인·저장소 절대경로")
    args = parser.parse_args(argv)
    try:
        build(args.output, kodfc_root=args.kodfc_root, catalog_path=args.catalog_path)
    except FileExistsError:
        parser.exit(2, "오류: 출력 파일이 이미 있습니다.\n")
    except ValueError as error:
        parser.exit(2, f"오류: {error}\n")
    print(f"만든 파일: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
