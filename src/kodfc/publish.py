"""Hugging Face Hub 공개: 점검 → 계획 저장 → 사용자 확인 → 업로드.

``prepare_publication``은 아무것도 올리지 않는다. 파일 지문, 개인정보 형태 검사, 출처·권리 확인
여부, 데이터셋 카드 초안을 담은 계획을 작업공간에 저장한다. ``publish``는 저장된 계획에
막는 항목이 없고 파일이 그대로일 때만, 호출자가 ``confirm=True``를 준 경우에 올린다.
개인정보 검사는 정규식 기반이며 통과가 개인정보 없음을 보증하지 않는다.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final, Protocol

from kodfc import __version__
from kodfc.analysis import profile_location
from kodfc.errors import KODFCError
from kodfc.fit import classify_license
from kodfc.text_encoding import detect_text_encoding
from kodfc.workspace import PUBLICATIONS_DIR, Workspace, write_private_json

HF_LICENSES: Final[tuple[str, ...]] = (
    "apache-2.0",
    "mit",
    "cc0-1.0",
    "cc-by-4.0",
    "cc-by-sa-4.0",
    "cc-by-nc-4.0",
    "cc-by-nc-sa-4.0",
    "cc-by-nd-4.0",
    "cc-by-nc-nd-4.0",
    "odc-by",
    "odbl",
    "pddl",
    "cdla-permissive-2.0",
    "other",
)
MAX_PUBLISH_FILES: Final[int] = 2_000
MAX_PUBLISH_BYTES: Final[int] = 5 * 1024**3
_SCAN_EXTENSIONS: Final[frozenset[str]] = frozenset({"csv", "tsv", "jsonl", "json", "txt", "md"})
_SCAN_BYTES_PER_FILE: Final[int] = 5 * 1024 * 1024
_SCAN_MAX_FILES: Final[int] = 200
_POSSIBLE_RRN: Final[str] = "possible_resident_registration_number"
# 하이픈 자리에 쓰이는 글자(하이픈·대시·빼기 기호)
_DASH: Final[str] = "\\-\u2010-\u2015\u2212"
_PHONE_SEPARATOR: Final[str] = f"[{_DASH}. \u00a0]{{0,3}}"
# 놓치면 그대로 공개되므로 넓게 찾는다. 잘못 찾은 것은 사용자가 확인하고 넘어갈 수 있다.
_PII_PATTERNS: Final[dict[str, re.Pattern[str]]] = {
    # 뒤 첫 자리 1~4는 내국인, 5~8은 외국인등록번호·국내거소신고번호다.
    "resident_registration_number": re.compile(rf"(?<!\d)\d{{6}} ?[{_DASH}] ?[1-8]\d{{6}}(?!\d)"),
    # 구분자가 없으면 바코드·일련번호와 모양이 같다. 앞 여섯 자리가 날짜일 때만 세고 따로 알린다.
    # 소수점 아래 숫자는 뺀다.
    _POSSIBLE_RRN: re.compile(
        r"(?<!\d)(?<!\d\.)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]) ?[1-8]\d{6}(?!\d)"
    ),
    # 010-0000-0000, 010 0000 0000, 010.0000.0000, (010)0000-0000, +82-10-0000-0000
    "mobile_phone_number": re.compile(
        rf"(?<!\d)(?:(?:\+|00)?82{_PHONE_SEPARATOR}(?:\(0\)|0)?|0)1[016789]\)?{_PHONE_SEPARATOR}"
        rf"\d{{3,4}}{_PHONE_SEPARATOR}\d{{4}}(?!\d)"
    ),
    # 앞을 고정하지 않으면 공백 없는 긴 문자열(base64 등)에서 길이의 제곱만큼 느려진다.
    "email_address": re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    ),
}
_REPO_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}/[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")
_PLAN_ID = re.compile(r"^[0-9a-f]{16}$")
_CHUNK: Final[int] = 1024 * 1024
_SIZE_CATEGORIES: Final[tuple[tuple[int, str], ...]] = (
    (1_000, "n<1K"),
    (10_000, "1K<n<10K"),
    (100_000, "10K<n<100K"),
    (1_000_000, "100K<n<1M"),
    (10_000_000, "1M<n<10M"),
)


class _VisibilityMismatch(Exception):
    """비공개 계획인데 대상 저장소가 이미 공개 상태일 때."""


class Uploader(Protocol):
    """Hub에 올리는 구현. 테스트는 가짜 구현을 넣는다."""

    def upload(
        self,
        *,
        repo_id: str,
        private: bool,
        files: Sequence[tuple[Path, str]],
        card: str,
        token: str,
    ) -> str: ...


class HubUploader:
    """``huggingface_hub``로 올리는 기본 구현(선택 의존성 ``kodfc[hf]``)."""

    def upload(
        self,
        *,
        repo_id: str,
        private: bool,
        files: Sequence[tuple[Path, str]],
        card: str,
        token: str,
    ) -> str:
        try:
            from huggingface_hub import CommitOperationAdd, HfApi
        except ImportError as error:
            raise KODFCError(
                "PUBLISH_DEPENDENCY_MISSING: 업로드에는 huggingface_hub가 필요합니다. "
                '`pip install "kodfc[hf]"`로 설치하세요.'
            ) from error
        api = HfApi(token=token)
        try:
            api.create_repo(repo_id, repo_type="dataset", private=private, exist_ok=True)
            if private and not api.repo_info(repo_id, repo_type="dataset").private:
                raise _VisibilityMismatch
            operations = [
                CommitOperationAdd(path_in_repo=name, path_or_fileobj=str(path))
                for path, name in files
            ]
            operations.append(
                CommitOperationAdd(path_in_repo="README.md", path_or_fileobj=card.encode("utf-8"))
            )
            api.create_commit(
                repo_id,
                repo_type="dataset",
                operations=operations,
                commit_message=f"Upload dataset with kodfc {__version__}",
            )
        except _VisibilityMismatch:
            raise KODFCError(
                "PUBLICATION_VISIBILITY_MISMATCH: 같은 이름의 공개 저장소가 이미 있습니다. 비공개 "
                "계획을 공개 저장소에 올리지 않았습니다. 다른 이름을 쓰거나 저장소를 비공개로 "
                "바꾼 뒤 다시 시도하세요."
            ) from None
        except Exception as error:
            # 라이브러리 오류 문구에 토큰이나 경로가 섞일 수 있어 종류만 알린다.
            raise KODFCError(
                f"PUBLISH_FAILED: Hugging Face 업로드에 실패했습니다({type(error).__name__}). "
                "토큰의 쓰기 권한과 저장소 이름을 확인하세요."
            ) from None
        return f"https://huggingface.co/datasets/{repo_id}"


def prepare_publication(
    workspace: Workspace,
    location: str,
    *,
    repo_id: str,
    license_id: str,
    pretty_name: str,
    description: str,
    languages: Sequence[str] = ("ko",),
    task_categories: Sequence[str] = (),
    private: bool = True,
    rights_confirmed: bool = False,
    pii_acknowledged: bool = False,
) -> dict[str, Any]:
    """공개 전 점검을 하고 계획을 저장한다. 아무것도 올리지 않는다."""

    if not _REPO_ID.match(repo_id) or ".." in repo_id:
        raise KODFCError("INVALID_REPO_ID: repo_id는 '소유자/이름' 형식이어야 합니다.")
    if license_id not in HF_LICENSES:
        raise KODFCError("INVALID_LICENSE: license는 " + ", ".join(HF_LICENSES) + " 중 하나입니다.")
    if not pretty_name.strip() or len(pretty_name) > 200 or len(pretty_name.splitlines()) > 1:
        raise KODFCError(
            "INVALID_CARD_FIELD: pretty_name은 1자 이상 200자 이하 한 줄이어야 합니다."
        )
    if not description.strip() or len(description) > 5000:
        raise KODFCError("INVALID_CARD_FIELD: description은 1자 이상 5000자 이하여야 합니다.")
    for value in (*languages, *task_categories):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value):
            raise KODFCError("INVALID_CARD_FIELD: 언어·태스크 값은 영문·숫자·-·_만 씁니다.")

    resolved = workspace.resolve(location)
    source = workspace.source_of(resolved)
    blocking: list[dict[str, str]] = []
    warnings: list[str] = []
    if resolved.kind == "download":
        # 내려받은 자료는 출처 기록이 있는 데이터셋 폴더 단위로만 공개 대상이 된다.
        if source is None:
            raise KODFCError(
                "SOURCE_RECORD_MISSING: 출처 기록이 있는 'downloads/제공처/ID' 폴더나 그 안의 "
                "파일만 공개를 준비할 수 있습니다."
            )
        _, redistribution = classify_license(source.get("license_text"))
        if not rights_confirmed:
            blocking.append(
                {
                    "code": "RIGHTS_CONFIRMATION_REQUIRED",
                    "message": (
                        "제공처에서 받은 자료입니다. 재배포가 허용되는지 사용자가 이용조건 원문을 "
                        "확인한 뒤 rights_confirmed=true로 다시 준비해야 합니다."
                    ),
                }
            )
        if redistribution != "allowed":
            warnings.append(
                "출처 기록의 라이선스 표기로는 재배포 허용 여부를 확인할 수 없습니다"
                f"(표기: {source.get('license_text') or '없음'})."
            )
    files = _collect_files(resolved.path)
    pii = _scan_pii(files)
    if pii["not_scanned_file_count"] or pii["partially_scanned_file_count"]:
        warnings.append(
            "개인정보 형태 검사를 하지 못했거나 앞부분만 본 파일이 있습니다"
            f"(검사 안 함 {pii['not_scanned_file_count']}개, 일부만 "
            f"{pii['partially_scanned_file_count']}개). 사용자가 직접 확인해야 합니다."
        )
    if pii["matches"] and not pii_acknowledged:
        message = (
            "개인정보 형태의 문자열이 있습니다. 사용자가 확인·정리한 뒤 "
            "pii_acknowledged=true로 다시 준비해야 합니다."
        )
        if _POSSIBLE_RRN in pii["matches"]:
            message += (
                f" {_POSSIBLE_RRN}는 하이픈 없는 13자리 숫자입니다. 주민등록번호인지 "
                "바코드·일련번호인지 사용자가 확인해야 합니다."
            )
        blocking.append({"code": "PII_REVIEW_REQUIRED", "message": message})
    if any(name.lower() == "readme.md" for _, name, _, _ in files):
        warnings.append(
            "폴더의 README.md는 올리지 않고, 생성한 데이터셋 카드를 README.md로 올립니다."
        )
        files = [item for item in files if item[1].lower() != "readme.md"]
    profile = _try_profile(workspace, location)
    card = _render_card(
        license_id=license_id,
        pretty_name=pretty_name.strip(),
        description=description.strip(),
        languages=languages,
        task_categories=task_categories,
        files=files,
        profile=profile,
        source=source,
        pii=pii,
    )
    plan: dict[str, Any] = {
        "format_version": "0.1.0",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "location": location,
        "repo_id": repo_id,
        "private": private,
        "license": license_id,
        "files": [
            {"path": name, "size_bytes": size, "sha256": digest} for _, name, size, digest in files
        ],
        "source": _public_source(source),
        "rights_confirmed": rights_confirmed,
        "pii_scan": pii,
        "pii_acknowledged": pii_acknowledged,
        "blocking": blocking,
        "warnings": warnings,
        "card": card,
    }
    plan_id = _plan_digest(plan)
    _write_plan(workspace, plan_id, plan)
    return {
        "plan_id": plan_id,
        "repo_id": repo_id,
        "private": private,
        "license": license_id,
        "file_count": len(files),
        "total_size_bytes": sum(size for _, _, size, _ in files),
        "files": plan["files"][:50],
        "files_truncated": len(files) > 50,
        "source": plan["source"],
        "pii_scan": pii,
        "blocking": blocking,
        "warnings": warnings,
        "card_preview": card[:3000],
        "ready": not blocking,
        "next_action": (
            "사용자에게 저장소 이름·공개 범위·파일 목록·카드 내용을 보여 주고 동의를 받은 뒤 "
            "publish_dataset(plan_id, confirm=true)를 호출하세요."
            if not blocking
            else "blocking 항목을 사용자와 해결한 뒤 prepare_publication을 다시 실행하세요."
        ),
    }


def publish(
    workspace: Workspace,
    plan_id: str,
    *,
    confirm: bool,
    token: str,
    uploader: Uploader | None = None,
) -> dict[str, Any]:
    """저장된 계획을 올린다. 계획 이후 파일이 바뀌었으면 거부한다."""

    if confirm is not True:
        raise KODFCError(
            "CONFIRMATION_REQUIRED: 사용자가 계획을 "
            "확인하고 동의한 뒤 confirm=true로 호출해야 합니다."
        )
    plan = _read_plan(workspace, plan_id)
    _check_publishable(plan)
    resolved = workspace.resolve(plan["location"])
    base = resolved.path if resolved.path.is_dir() else resolved.path.parent
    uploads: list[tuple[Path, str]] = []
    for item in plan["files"]:
        path = base / item["path"]
        if path.is_symlink() or not path.is_file() or _sha256_or_none(path) != item["sha256"]:
            raise KODFCError(
                "PUBLICATION_STALE: 계획을 만든 뒤 파일이 바뀌었습니다. prepare_publication을 다시 "
                "실행해 점검을 새로 받으세요."
            )
        uploads.append((path, item["path"]))
    url = (uploader or HubUploader()).upload(
        repo_id=plan["repo_id"],
        private=bool(plan["private"]),
        files=uploads,
        card=plan["card"],
        token=token,
    )
    plan["published_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    plan["published_url"] = url
    _write_plan(workspace, plan_id, plan)
    return {
        "plan_id": plan_id,
        "repo_id": plan["repo_id"],
        "url": url,
        "private": bool(plan["private"]),
        "file_count": len(uploads),
        "note": (
            "비공개로 올렸습니다. 공개 전환은 Hub 저장소 설정에서 직접 하세요."
            if plan["private"]
            else "공개 저장소로 올렸습니다."
        ),
    }


def check_plan(workspace: Workspace, plan_id: str) -> None:
    """올리기 전에 계획이 있고 막는 항목이 없는지 확인한다."""

    _check_publishable(_read_plan(workspace, plan_id))


def _check_publishable(plan: dict[str, Any]) -> None:
    if plan["blocking"]:
        raise KODFCError(
            "PUBLICATION_BLOCKED: 계획에 해결되지 않은 항목이 있습니다. prepare_publication 결과의 "
            "blocking을 해결하고 다시 준비하세요."
        )
    if plan.get("published_at"):
        # 사용자의 동의 한 번은 업로드 한 번에만 쓴다.
        raise KODFCError(
            "PUBLICATION_ALREADY_DONE: 이 계획은 이미 올렸습니다. 다시 올리려면 "
            "prepare_publication으로 새 계획을 만들어 사용자의 동의를 다시 받으세요."
        )


def _collect_files(target: Path) -> list[tuple[Path, str, int, str]]:
    try:
        if target.is_file():
            candidates = [(target, target.name)]
        else:
            candidates = []
            for current, dirs, names in os.walk(target, followlinks=False):
                dirs[:] = sorted(name for name in dirs if not name.startswith("."))
                for name in sorted(names):
                    path = Path(current) / name
                    if name.startswith(".") or path.is_symlink() or not path.is_file():
                        continue
                    candidates.append((path, path.relative_to(target).as_posix()))
            candidates.sort(key=lambda item: item[1])
        if not candidates:
            raise KODFCError("NOTHING_TO_PUBLISH: 올릴 파일이 없습니다.")
        if len(candidates) > MAX_PUBLISH_FILES:
            raise KODFCError(f"PUBLICATION_TOO_LARGE: 파일이 {MAX_PUBLISH_FILES:,}개를 넘습니다.")
        files = []
        total = 0
        for path, name in candidates:
            size = path.stat().st_size
            total += size
            if total > MAX_PUBLISH_BYTES:
                raise KODFCError(
                    f"PUBLICATION_TOO_LARGE: 전체 크기가 {MAX_PUBLISH_BYTES:,}바이트를 넘습니다."
                )
            files.append((path, name, size, _sha256(path)))
    except OSError as error:
        raise KODFCError("LOCATION_NOT_FOUND: 공개할 파일을 읽을 수 없습니다.") from error
    return files


def _scan_pii(files: list[tuple[Path, str, int, str]]) -> dict[str, Any]:
    """개인정보 형태의 문자열 개수만 센다. 맞은 값 자체는 어디에도 남기지 않는다."""

    counts = {name: 0 for name in _PII_PATTERNS}
    flagged: list[str] = []
    opened = 0
    scanned = 0
    skipped = 0
    partial = 0
    for path, name, _, _ in files:
        extension = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if extension not in _SCAN_EXTENSIONS or opened >= _SCAN_MAX_FILES:
            skipped += 1
            continue
        try:
            with path.open("rb") as handle:
                data = handle.read(_SCAN_BYTES_PER_FILE + 1)
        except OSError:
            skipped += 1
            continue
        opened += 1
        truncated = len(data) > _SCAN_BYTES_PER_FILE
        data = data[:_SCAN_BYTES_PER_FILE]
        encoding = detect_text_encoding(io.BytesIO(data), complete=not truncated)
        text = data.decode(encoding or "utf-8", errors="replace")
        if encoding is None or "\0" in text:
            # 글자로 제대로 해석하지 못한 파일(BOM 없는 UTF-16, 이진 자료 등)은 찾은 것만 세고
            # 검사한 파일로 치지 않는다.
            skipped += 1
        else:
            scanned += 1
            partial += truncated
        found = False
        for kind, pattern in _PII_PATTERNS.items():
            matches = len(pattern.findall(text))
            counts[kind] += matches
            found = found or matches > 0
        if found and len(flagged) < 20:
            flagged.append(name)
    return {
        "matches": {kind: count for kind, count in counts.items() if count},
        "files_with_matches": flagged,
        "scanned_file_count": scanned,
        "not_scanned_file_count": skipped,
        "partially_scanned_file_count": partial,
        "method": (
            f"정규식 검사(파일당 앞 {_SCAN_BYTES_PER_FILE // 1024**2}MB, 텍스트 형식만). "
            "통과가 개인정보 없음을 보증하지 않습니다."
        ),
    }


def _try_profile(workspace: Workspace, location: str) -> dict[str, Any] | None:
    try:
        return profile_location(workspace, location)
    except (KODFCError, ValueError):
        return None


def _render_card(
    *,
    license_id: str,
    pretty_name: str,
    description: str,
    languages: Sequence[str],
    task_categories: Sequence[str],
    files: list[tuple[Path, str, int, str]],
    profile: dict[str, Any] | None,
    source: dict[str, Any] | None,
    pii: dict[str, Any],
) -> str:
    record_count = profile.get("record_count") if profile else None
    front = [
        "---",
        f"license: {license_id}",
        f"pretty_name: {json.dumps(pretty_name, ensure_ascii=False)}",
    ]
    if languages:
        front.append("language:")
        front.extend(f"- {value}" for value in languages)
    if task_categories:
        front.append("task_categories:")
        front.extend(f"- {value}" for value in task_categories)
    if isinstance(record_count, int):
        front.extend(["size_categories:", f"- {_size_category(record_count)}"])
    front.extend(["tags:", "- kodfc", "---", ""])
    lines = [*front, f"# {pretty_name}", "", description, "", "## 구성", ""]
    lines.append(f"- 파일 {len(files):,}개, {sum(size for _, _, size, _ in files):,}바이트")
    if profile is not None and isinstance(record_count, int):
        formats = ", ".join(profile.get("formats") or [])
        lines.append(f"- 레코드 {record_count:,}건 (형식: {formats})")
    lines.extend(
        f"- `{_one_line(name).replace('`', "'")}` ({size:,}바이트)"
        for _, name, size, _ in files[:30]
    )
    if len(files) > 30:
        lines.append(f"- … 외 {len(files) - 30:,}개")
    lines.extend(["", "## 출처와 이용조건", ""])
    if source is not None:
        # 제공처가 준 문구는 자료일 뿐이다. 카드에 제목·링크·줄을 만들지 못하게 옮긴다.
        title = _inline(source.get("title") or source.get("dataset_id"))
        url = source.get("url")
        origin = f"[{title}]({url})" if _is_plain_url(url) else title
        lines.append(
            f"- 원자료: {origin} "
            f"({_inline(source.get('provider'))}, 받은 시각 {_inline(source.get('retrieved_at'))})"
        )
        license_text = _inline(source.get("license_text")) or "확인되지 않음"
        lines.append(f"- 제공처 이용조건 표기: {license_text}")
        lines.append("- 재배포 가능 여부는 게시자가 제공처 이용조건을 확인했습니다.")
    else:
        lines.append(
            "- 게시자가 등록한 데이터 폴더의 자료입니다. 출처와 권리는 게시자가 확인합니다."
        )
    lines.append(f"- 이 저장소의 라이선스: `{license_id}`")
    if profile:
        duplicate = profile.get("duplicate_signal") or {}
        lines.extend(
            [
                "",
                "## 프로파일 요약",
                "",
                f"- 빈 레코드 {profile.get('empty_record_count')}건, 형식 오류 "
                f"{profile.get('invalid_record_count')}건",
                f"- 중복 레코드 {duplicate.get('duplicate_record_count')}건 "
                f"(표본 기준, 방법: {duplicate.get('method')})",
                f"- 입력 지문: `{profile.get('input_fingerprint')}`",
            ]
        )
    lines.extend(
        [
            "",
            "## 한계",
            "",
            "- 위 수치는 구조 통계이며 대표성·정답 정확성·모델 성능을 보증하지 않습니다.",
            f"- 개인정보 점검: {pii['method']}",
            "",
            "이 카드는 "
            f"[KoDFC](https://github.com/PyTorchKR/KoDFC) {__version__}로 초안을 만들었습니다.",
            "",
        ]
    )
    return "\n".join(lines)


_MARKDOWN_SPECIAL = re.compile(r"([\\`*_\[\]()<>#|!~])")
_PLAIN_URL = re.compile(r"https?://[^\s()<>\[\]`\"]{1,2000}")
_MAX_INLINE_CHARS: Final[int] = 1000


def _one_line(value: Any) -> str:
    return " ".join(str(value).split()) if value is not None else ""


def _inline(value: Any) -> str:
    """제공처가 준 값을 한 줄의 글자로만 옮긴다(Markdown 문법으로 읽히지 않게)."""

    return _MARKDOWN_SPECIAL.sub(r"\\\1", _one_line(value)[:_MAX_INLINE_CHARS])


def _is_plain_url(value: Any) -> bool:
    return isinstance(value, str) and _PLAIN_URL.fullmatch(value) is not None


def _size_category(count: int) -> str:
    for limit, label in _SIZE_CATEGORIES:
        if count < limit:
            return label
    return "n>10M"


def _public_source(source: dict[str, Any] | None) -> dict[str, Any] | None:
    if source is None:
        return None
    keys = ("provider", "dataset_id", "title", "url", "license_text", "retrieved_at")
    return {key: source.get(key) for key in keys}


def _plan_digest(plan: dict[str, Any]) -> str:
    """게시 기록을 뺀 계획 내용의 지문. 계획 파일이 손으로 고쳐졌는지 확인하는 데 쓴다."""

    content = {key: value for key, value in plan.items() if not key.startswith("published_")}
    payload = json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]


def _plan_path(workspace: Workspace, plan_id: str) -> Path:
    if not _PLAN_ID.match(plan_id):
        raise KODFCError("INVALID_PLAN_ID: plan_id는 prepare_publication이 돌려준 값이어야 합니다.")
    return workspace.subdir(PUBLICATIONS_DIR) / f"{plan_id}.json"


def _write_plan(workspace: Workspace, plan_id: str, plan: dict[str, Any]) -> None:
    write_private_json(_plan_path(workspace, plan_id), plan, what="공개 계획")


def _read_plan(workspace: Workspace, plan_id: str) -> dict[str, Any]:
    try:
        document = json.loads(_plan_path(workspace, plan_id).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise KODFCError(
            "PLAN_NOT_FOUND: 해당 공개 계획이 없습니다. prepare_publication을 먼저 실행하세요."
        ) from error
    required = ("location", "repo_id", "private", "files", "blocking", "card")
    valid = (
        isinstance(document, dict)
        and all(key in document for key in required)
        and isinstance(document["files"], list)
        and isinstance(document["blocking"], list)
        and isinstance(document["card"], str)
        and all(
            isinstance(item, dict)
            and isinstance(item.get("path"), str)
            and isinstance(item.get("sha256"), str)
            and not item["path"].startswith("/")
            and not any(part in {"", ".", ".."} for part in item["path"].split("/"))
            for item in document["files"]
        )
    )
    if not valid or _plan_digest(document) != plan_id:
        raise KODFCError(
            "PLAN_NOT_FOUND: 공개 계획이 손상됐거나 바뀌었습니다. prepare_publication을 다시 "
            "실행하세요."
        )
    result: dict[str, Any] = document
    return result


def _sha256_or_none(path: Path) -> str | None:
    try:
        return _sha256(path)
    except OSError:
        return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
