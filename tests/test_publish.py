from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from kodfc.errors import KODFCError
from kodfc.providers.base import ProviderDataset, SavedFile
from kodfc.publish import _PII_PATTERNS, prepare_publication, publish
from kodfc.workspace import DataRoot, Workspace


class RecordingUploader:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def upload(
        self,
        *,
        repo_id: str,
        private: bool,
        files: Sequence[tuple[Path, str]],
        card: str,
        token: str,
    ) -> str:
        self.calls.append(
            {
                "repo_id": repo_id,
                "private": private,
                "names": [name for _, name in files],
                "card": card,
                "token": token,
            }
        )
        return f"https://huggingface.co/datasets/{repo_id}"


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    mine = tmp_path / "mine"
    (mine / "sub").mkdir(parents=True)
    (mine / "train.jsonl").write_text('{"text": "안녕하세요"}\n{"text": "반갑습니다"}\n', "utf-8")
    (mine / "sub" / "notes.txt").write_text("설명 문서\n", "utf-8")
    (mine / ".secret").write_text("x", "utf-8")
    return Workspace(tmp_path / "ws", {"mine": DataRoot("mine", mine.resolve(), preview=True)})


def _prepare(workspace: Workspace, location: str = "@mine", **overrides: Any) -> dict[str, Any]:
    arguments: dict[str, Any] = {
        "repo_id": "tester/korean-greetings",
        "license_id": "cc-by-4.0",
        "pretty_name": "한국어 인사말",
        "description": "합성 인사말 문장 모음",
        "task_categories": ["text-classification"],
    }
    arguments.update(overrides)
    return prepare_publication(workspace, location, **arguments)


def test_own_data_plan_then_confirmed_publish(workspace: Workspace) -> None:
    plan = _prepare(workspace)
    assert plan["ready"] is True and plan["private"] is True and plan["source"] is None
    assert [item["path"] for item in plan["files"]] == ["sub/notes.txt", "train.jsonl"]
    assert "license: cc-by-4.0" in plan["card_preview"]
    assert "레코드 3건" in plan["card_preview"] and "- n<1K" in plan["card_preview"]

    uploader = RecordingUploader()
    with pytest.raises(KODFCError, match="CONFIRMATION_REQUIRED"):
        publish(workspace, plan["plan_id"], confirm=False, token="t", uploader=uploader)
    assert uploader.calls == []

    result = publish(workspace, plan["plan_id"], confirm=True, token="hf_T", uploader=uploader)
    assert result["url"].endswith("tester/korean-greetings") and result["private"] is True
    assert uploader.calls[0]["names"] == ["sub/notes.txt", "train.jsonl"]
    assert "hf_T" not in str(result)

    # 동의 한 번은 업로드 한 번에만 쓰인다. 다시 올리려면 새 계획이 필요하다.
    with pytest.raises(KODFCError, match="PUBLICATION_ALREADY_DONE"):
        publish(workspace, plan["plan_id"], confirm=True, token="hf_T", uploader=uploader)
    assert len(uploader.calls) == 1
    again = _prepare(workspace)
    assert again["ready"] is True
    publish(workspace, again["plan_id"], confirm=True, token="hf_T", uploader=uploader)
    assert len(uploader.calls) == 2


def test_changed_files_invalidate_the_plan(workspace: Workspace) -> None:
    plan = _prepare(workspace)
    (workspace.data_roots["mine"].path / "train.jsonl").write_text('{"text": "바뀜"}\n', "utf-8")
    with pytest.raises(KODFCError, match="PUBLICATION_STALE"):
        publish(workspace, plan["plan_id"], confirm=True, token="t", uploader=RecordingUploader())


def test_pii_shapes_block_until_acknowledged_and_values_are_not_echoed(
    workspace: Workspace,
) -> None:
    path = workspace.data_roots["mine"].path / "people.csv"
    path.write_text("name,rrn,phone\n홍길동,900101-1234567,010-1234-5678\n", "utf-8")
    plan = _prepare(workspace)
    assert plan["ready"] is False
    assert [item["code"] for item in plan["blocking"]] == ["PII_REVIEW_REQUIRED"]
    assert plan["pii_scan"]["matches"] == {
        "resident_registration_number": 1,
        "mobile_phone_number": 1,
    }
    assert "900101" not in str(plan) and "1234-5678" not in str(plan)
    with pytest.raises(KODFCError, match="PUBLICATION_BLOCKED"):
        publish(workspace, plan["plan_id"], confirm=True, token="t", uploader=RecordingUploader())
    assert _prepare(workspace, pii_acknowledged=True)["ready"] is True


def test_provider_data_requires_rights_confirmation(workspace: Workspace) -> None:
    directory, location = workspace.download_dir("aihub", "569")
    (directory / "data.txt").write_text("합성 문장\n", "utf-8")
    dataset = ProviderDataset("aihub", "569", "합성 행정 문서", "https://aihub.or.kr/x")
    workspace.record_source(directory, dataset, [SavedFile("data.txt", 14, "0" * 64)])

    plan = _prepare(workspace, location)
    assert [item["code"] for item in plan["blocking"]] == ["RIGHTS_CONFIRMATION_REQUIRED"]
    assert plan["source"]["provider"] == "aihub" and plan["warnings"]
    confirmed = _prepare(workspace, location, rights_confirmed=True)
    assert confirmed["ready"] is True and "합성 행정 문서" in confirmed["card_preview"]


def test_provider_text_cannot_add_markup_to_the_card(workspace: Workspace) -> None:
    directory, location = workspace.download_dir("huggingface", "synthetic/qa")
    (directory / "data.txt").write_text("합성 문장\n", "utf-8")
    dataset = ProviderDataset(
        "huggingface",
        "synthetic/qa",
        "제목](https://evil.example/x)\n# 가짜 제목\n[click",
        "javascript:alert(1)",
        license_text="자유 이용\n\n## 가짜 절\n[여기](https://evil.example/y)",
    )
    workspace.record_source(directory, dataset, [SavedFile("data.txt", 14, "0" * 64)])

    card = _prepare(workspace, location, rights_confirmed=True)["card_preview"]
    headings = [line for line in card.splitlines() if line.startswith("#")]
    assert headings == [
        "# 한국어 인사말",
        "## 구성",
        "## 출처와 이용조건",
        "## 프로파일 요약",
        "## 한계",
    ]
    assert "](https://evil.example" not in card and "(javascript:" not in card
    # 글자는 남는다. 문법으로 읽히지 않을 뿐이다.
    assert "가짜 제목" in card and "자유 이용" in card

    workspace.record_source(
        directory,
        ProviderDataset("huggingface", "synthetic/qa", "합성 QA", "https://huggingface.co/x"),
        [SavedFile("data.txt", 14, "0" * 64)],
    )
    linked = _prepare(workspace, location, rights_confirmed=True)["card_preview"]
    assert "[합성 QA](https://huggingface.co/x)" in linked


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"repo_id": "no-owner"}, "INVALID_REPO_ID"),
        ({"license_id": "my-license"}, "INVALID_LICENSE"),
        ({"pretty_name": "a\nb"}, "INVALID_CARD_FIELD"),
        ({"languages": ["ko; rm -rf"]}, "INVALID_CARD_FIELD"),
    ],
)
def test_invalid_arguments(workspace: Workspace, overrides: dict[str, Any], code: str) -> None:
    with pytest.raises(KODFCError, match=code):
        _prepare(workspace, **overrides)


def test_unknown_plan_id(workspace: Workspace) -> None:
    for plan_id in ("0" * 16, "../../x"):
        with pytest.raises(KODFCError) as raised:
            publish(workspace, plan_id, confirm=True, token="t", uploader=RecordingUploader())
        assert raised.value.code in {"PLAN_NOT_FOUND", "INVALID_PLAN_ID"}


def _scan(workspace: Workspace, data: bytes, name: str = "people.csv") -> dict[str, Any]:
    (workspace.data_roots["mine"].path / name).write_bytes(data)
    scan: dict[str, Any] = _prepare(workspace)["pii_scan"]
    return scan


# 모두 합성 값이다.
@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("900101-1234567", "resident_registration_number"),
        ("900101-5234567", "resident_registration_number"),
        ("050101-8234567", "resident_registration_number"),
        ("900101 - 2234567", "resident_registration_number"),
        ("900101\u20131234567", "resident_registration_number"),
        ("9001011234567", "possible_resident_registration_number"),
        ("9001011234567.0", "possible_resident_registration_number"),
        ("900101 5234567", "possible_resident_registration_number"),
        ("010-0000-0000", "mobile_phone_number"),
        ("01000000000", "mobile_phone_number"),
        ("010 0000 0000", "mobile_phone_number"),
        ("010.0000.0000", "mobile_phone_number"),
        ("H.P.010 - 0000 - 0000", "mobile_phone_number"),
        ("(010)0000-0000", "mobile_phone_number"),
        ("011-000-0000", "mobile_phone_number"),
        ("+82-10-0000-0000", "mobile_phone_number"),
        ("+82 (0)10 0000 0000", "mobile_phone_number"),
        ("821000000000", "mobile_phone_number"),
        ("tester.name+tag@example.com", "email_address"),
    ],
)
def test_pii_shapes_are_found_once_and_block(workspace: Workspace, text: str, kind: str) -> None:
    (workspace.data_roots["mine"].path / "people.csv").write_text(f"v\n{text}\n", "utf-8")
    plan = _prepare(workspace)
    assert plan["pii_scan"]["matches"] == {kind: 1}
    assert plan["pii_scan"]["files_with_matches"] == ["people.csv"]
    assert [item["code"] for item in plan["blocking"]] == ["PII_REVIEW_REQUIRED"]
    assert ("바코드" in plan["blocking"][0]["message"]) == kind.startswith("possible_")


@pytest.mark.parametrize(
    "text",
    [
        "1767225600000",  # 밀리초 시각: 앞 여섯 자리가 날짜가 아니다
        "0.9001011234567",  # 소수점 아래 숫자
        "19001011234567",  # 14자리
        "900101-9234567",
        "2026-12-29 10:00:00",
        "02-000-0000",  # 유선 전화는 기관 대표 번호가 많아 세지 않는다
        "user@localhost",
    ],
)
def test_other_numbers_are_not_counted_as_pii(workspace: Workspace, text: str) -> None:
    assert _scan(workspace, f"v\n{text}\n".encode())["matches"] == {}


@pytest.mark.parametrize("encoding", ["cp949", "utf-16"])
def test_pii_scan_reads_korean_encodings(workspace: Workspace, encoding: str) -> None:
    scan = _scan(workspace, "이름,번호\n홍길동,900101-1234567\n".encode(encoding))
    assert scan["matches"] == {"resident_registration_number": 1}
    assert (scan["scanned_file_count"], scan["not_scanned_file_count"]) == (3, 0)


@pytest.mark.parametrize(
    "data",
    ["번호\n900101-1234567\n".encode("utf-16-le"), "v\n900101-1234567\n".encode("utf-16-le")],
)
def test_unreadable_text_is_not_reported_as_scanned(workspace: Workspace, data: bytes) -> None:
    (workspace.data_roots["mine"].path / "people.csv").write_bytes(data)
    plan = _prepare(workspace)
    assert plan["pii_scan"]["scanned_file_count"] == 2
    assert plan["pii_scan"]["not_scanned_file_count"] == 1
    assert any("검사 안 함 1개" in item for item in plan["warnings"])


def test_pii_found_in_a_partly_broken_file_still_blocks(workspace: Workspace) -> None:
    scan = _scan(workspace, b"caf\xe9 au lait\n900101-1234567\n")
    assert scan["matches"] == {"resident_registration_number": 1}
    assert scan["not_scanned_file_count"] == 1


def test_pii_scan_time_does_not_explode_on_long_unbroken_text() -> None:
    # 고치기 전에는 길이의 제곱에 비례해 이 길이에서 30초가량 걸렸다. 지금은 몇 밀리초다.
    text = "A" * 200_000
    started = time.perf_counter()
    assert all(not pattern.findall(text) for pattern in _PII_PATTERNS.values())
    assert time.perf_counter() - started < 5
