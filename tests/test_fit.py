from __future__ import annotations

from typing import Any

import pytest

from kodfc.errors import KODFCError
from kodfc.fit import assess_fit, classify_license, parse_problem_spec

HF_DATASET: dict[str, Any] = {
    "provider": "huggingface",
    "ref": "huggingface:synthetic/korean-qa",
    "license_text": "cc-by-4.0",
    "access_type": "open",
    "languages": ["ko"],
    "modalities": ["text"],
    "tasks": ["question-answering"],
    "formats": ["parquet"],
    "updated_at": "2026-03-01T00:00:00.000Z",
}
AIHUB_CATALOG: dict[str, Any] = {
    "dataset_id": "aihub-71565",
    "languages": ["ko"],
    "modalities": ["text"],
    "tasks": ["question_answering"],
    "access": {"type": "approval_required"},
    "license": {
        "name": None,
        "commercial_use": "unknown",
        "redistribution": "unknown",
        "basis": "unknown",
    },
    "metadata": {"updated_at": "2023-12-01", "sample_count": 1000000, "file_formats": ["JSON"]},
}
PROFILE: dict[str, Any] = {
    "input_fingerprint": "sha256:" + "1" * 64,
    "column_name_mode": "plain",
    "columns": [{"name": "question"}, {"name": "answer"}],
    "record_count": 800,
    "total_size_bytes": 4096,
    "formats": ["jsonl"],
}


def _spec(*requirements: dict[str, Any]) -> dict[str, Any]:
    return {
        "goal": "한국어 고객 문의 QA 모델 미세조정",
        "data_role": "finetuning",
        "requirements": list(requirements),
    }


def test_same_dataset_differs_by_problem() -> None:
    commercial = assess_fit(
        _spec(
            {"id": "biz", "kind": "commercial_use"},
            {"id": "lang", "kind": "language", "value": "ko"},
        ),
        HF_DATASET,
    )
    assert commercial["conclusion"] == "candidate"
    assert commercial["results"][0]["evidence"][0]["basis"] == "provider_declared"

    english = assess_fit(
        _spec({"id": "lang", "kind": "language", "value": ["ko", "en"]}), HF_DATASET
    )
    assert english["conclusion"] == "excluded" and english["summary"]["blocking"] == ["lang"]
    assert "score" not in english and "rank" not in english


def test_unknown_rights_are_not_hidden_by_other_strengths() -> None:
    result = assess_fit(
        _spec(
            {"id": "biz", "kind": "commercial_use"},
            {"id": "open", "kind": "no_approval"},
            {"id": "size", "kind": "min_records", "value": 1000},
            {"id": "fresh", "kind": "updated_after", "value": "2024", "priority": "should"},
            {"id": "domain", "kind": "custom", "value": "콜센터 말투를 포함해야 함"},
        ),
        AIHUB_CATALOG,
    )
    by_id = {item["requirement_id"]: item for item in result["results"]}
    assert by_id["biz"]["status"] == "unknown" and by_id["biz"]["next_action"]
    assert by_id["open"]["status"] == "not_met"
    assert by_id["size"]["status"] == "met"
    assert by_id["fresh"]["status"] == "not_met"
    assert by_id["domain"]["status"] == "unknown"
    assert result["conclusion"] == "excluded"
    assert result["summary"]["blocking"] == ["open"]
    assert result["summary"]["unverified_must"] == ["biz", "domain"]
    assert result["summary"]["should"]["not_met"] == 1


def test_profile_evidence_overrides_declared_and_checks_fields() -> None:
    spec = _spec(
        {"id": "cols", "kind": "required_fields", "value": ["question", "answer", "context"]},
        {"id": "n", "kind": "min_records", "value": 1000},
        {"id": "fmt", "kind": "format", "value": ["jsonl", "csv"]},
        {"id": "size", "kind": "max_size_bytes", "value": 10_000},
    )
    without = {r["requirement_id"]: r for r in assess_fit(spec, HF_DATASET)["results"]}
    assert (
        without["cols"]["status"] == "unknown" and "profile_data" in without["cols"]["next_action"]
    )
    assert without["fmt"]["status"] == "not_met"

    result = assess_fit(spec, HF_DATASET, profile=PROFILE)
    with_profile = {r["requirement_id"]: r for r in result["results"]}
    assert with_profile["cols"]["observed"] == {"missing": ["context"]}
    assert with_profile["n"]["status"] == "not_met"
    assert with_profile["n"]["evidence"][0]["source"] == "profile"
    assert with_profile["fmt"]["status"] == "met" and with_profile["size"]["status"] == "met"
    assert result["evidence_used"]["profile_fingerprint"] == PROFILE["input_fingerprint"]

    hashed = assess_fit(spec, HF_DATASET, profile={**PROFILE, "column_name_mode": "sha256"})
    assert hashed["results"][0]["status"] == "unknown"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("cc-by-4.0", ("allowed", "allowed")),
        ("CC BY-NC-SA 4.0", ("prohibited", "conditional")),
        ("공공누리 제1유형", ("allowed", "allowed")),
        ("공공누리 제2유형", ("prohibited", "conditional")),
        ("cc-by-sa-4.0", ("allowed", "conditional")),
        ("cc-by-nd-4.0", ("allowed", "conditional")),
        # 부분 일치로 허용이라고 읽으면 안 되는 문구들
        ("공공누리 제2유형: 출처표시 + 상업적 이용금지", ("unknown", "unknown")),
        ("CC BY 4.0 (non-commercial use only)", ("unknown", "unknown")),
        ("Unlicensed - all rights reserved", ("unknown", "unknown")),
        ("Not Apache; proprietary", ("unknown", "unknown")),
        ("공공누리 제1유형 아님, 별도 협의", ("unknown", "unknown")),
        ("연구 목적에 한함 (CC-BY 준용)", ("unknown", "unknown")),
        ("이용허락범위 제한 없음", ("allowed", "allowed")),
        ("공공저작물 : 출처표시 (제 1유형)", ("allowed", "allowed")),
        ("공공저작물 : 출처표시+상업적이용금지 (제 2유형)", ("unknown", "unknown")),
        ("other", ("unknown", "unknown")),
        ("https://data.go.kr/ugs/selectPortalPolicyView.do", ("unknown", "unknown")),
        (None, ("unknown", "unknown")),
    ],
)
def test_license_terms_are_read_only_from_known_licenses(
    text: str | None, expected: tuple[str, str]
) -> None:
    assert classify_license(text) == expected


@pytest.mark.parametrize(
    "document",
    [
        {"goal": "", "requirements": [{"kind": "custom", "value": "x"}]},
        {"goal": "g", "requirements": []},
        {"goal": "g", "requirements": [{"kind": "score"}]},
        {"goal": "g", "requirements": [{"kind": "min_records", "value": "many"}]},
        {"goal": "g", "requirements": [{"kind": "updated_after", "value": "last year"}]},
        {"goal": "g", "data_role": "magic", "requirements": [{"kind": "commercial_use"}]},
        {
            "goal": "g",
            "requirements": [
                {"id": "a", "kind": "commercial_use"},
                {"id": "a", "kind": "no_approval"},
            ],
        },
        {"goal": "g", "requirements": [{"kind": "commercial_use", "value": False}]},
    ],
)
def test_invalid_specs_are_rejected(document: dict[str, Any]) -> None:
    with pytest.raises(KODFCError, match="INVALID_PROBLEM_SPEC"):
        parse_problem_spec(document)


def test_dates_are_normalized_before_comparison_and_api_key_is_not_approval_free() -> None:
    spec = _spec(
        {"id": "fresh", "kind": "updated_after", "value": "2023-12"},
        {"id": "open", "kind": "no_approval"},
    )
    compact = {**HF_DATASET, "updated_at": "202306", "access_type": "api_key"}
    by_id = {r["requirement_id"]: r for r in assess_fit(spec, compact)["results"]}
    assert by_id["fresh"]["status"] == "not_met"
    assert by_id["open"]["status"] == "unknown"
    coarse = {**HF_DATASET, "updated_at": "2023"}
    assert assess_fit(spec, coarse)["results"][0]["status"] == "unknown"
    dotted = {**HF_DATASET, "updated_at": "2024.01.15"}
    assert assess_fit(spec, dotted)["results"][0]["status"] == "met"
