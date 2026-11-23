#!/bin/sh
# Claude Desktop 확장에서 KoDFC 읽기 전용 MCP 서버를 실행한다.
# $1: uv sync로 .venv를 만든 KoDFC 저장소, $2: 조회할 저장소 루트나 수집 색인(비우면 $1).
# 경로는 오류 메시지에 넣지 않는다.
set -eu

setting() {
  # 사용자가 비워 둔 설정은 치환되지 않은 ${user_config.*} 그대로 올 수 있다.
  case "${1-}" in
    '' | '${user_config.'*) printf '' ;;
    '${HOME}'*) printf '%s%s' "$HOME" "${1#'${HOME}'}" ;;
    '~/'*) printf '%s%s' "$HOME" "${1#'~'}" ;;
    *) printf '%s' "$1" ;;
  esac
}

root=$(setting "${1-}")
target=$(setting "${2-}")
if [ -z "$root" ]; then
  echo "KoDFC 확장 설정에서 KoDFC 저장소 폴더를 지정하세요." >&2
  exit 2
fi
[ -n "$target" ] || target=$root
python=$root/.venv/bin/python
if [ ! -x "$python" ]; then
  echo "KoDFC 저장소에 .venv/bin/python이 없습니다. 저장소에서 uv sync를 실행하세요." >&2
  exit 2
fi
if [ -f "$target/manifest.json" ] && [ -f "$target/catalog.sqlite" ]; then
  exec "$python" -m kodfc.mcp_server --inventory-index "$target"
fi
if [ -f "$target/catalog/datasets.jsonl" ]; then
  exec "$python" -m kodfc.mcp_server --repository-root "$target"
fi
echo "카탈로그 폴더가 아닙니다. 수집 색인(manifest.json, catalog.sqlite) 또는 저장소 루트(catalog/datasets.jsonl)를 지정하세요." >&2
exit 2
