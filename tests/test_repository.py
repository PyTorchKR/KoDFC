from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

import kodfc.repository as repository_module
from kodfc.errors import KODFCError
from kodfc.repository import DatasetCatalogService, RepositoryConfig
from kodfc.validation import ValidationReport


def _service(repository_root: Path, *, max_results: int = 50) -> DatasetCatalogService:
    return DatasetCatalogService(
        RepositoryConfig(repository_root=repository_root, max_results=max_results)
    )


def test_search_and_get_dataset(repository_root: Path) -> None:
    service = _service(repository_root)

    result = service.search_datasets(
        query="한국어",
        task="retrieval",
        language="ko",
        access_type="open",
    )

    assert result["total"] == 1
    assert result["offset"] == 0
    assert result["items"][0]["dataset_id"] == "example-korean-text"
    assert service.get_dataset("example-korean-text")["name"]["ko"].startswith("예시")


def test_search_returns_copy_and_enforces_limits(repository_root: Path) -> None:
    service = _service(repository_root, max_results=25)
    result = service.search_datasets(limit=1)
    result["items"][0]["dataset_id"] = "mutated"

    assert service.get_dataset("example-korean-text")["dataset_id"] == "example-korean-text"
    with pytest.raises(KODFCError, match="INVALID_LIMIT"):
        service.search_datasets(limit=0)
    with pytest.raises(KODFCError, match="INVALID_LIMIT"):
        service.search_datasets(limit=26)
    with pytest.raises(KODFCError, match="INVALID_OFFSET"):
        service.search_datasets(offset=-1)


def test_get_fitness_card_and_status(repository_root: Path) -> None:
    service = _service(repository_root)

    card = service.get_fitness_card("example-korean-text")
    status = service.get_catalog_status()

    assert card["dataset_id"] == "example-korean-text"
    assert status == {
        "dataset_count": 1,
        "linked_card_count": 1,
        "valid_card_count": 1,
        "issue_count": 0,
        "is_valid": True,
        "issues": [],
        "schema_version": "0.1.0",
        "read_only": True,
    }


def test_unknown_and_unsafe_dataset_id_are_rejected(repository_root: Path) -> None:
    service = _service(repository_root)

    with pytest.raises(KODFCError, match="DATASET_NOT_FOUND"):
        service.get_dataset("does-not-exist")
    with pytest.raises(KODFCError, match="INVALID_DATASET_ID"):
        service.get_dataset("../../secret")


def test_unknown_source_reference_rejects_repository(repository_root: Path) -> None:
    catalog = repository_root / "catalog" / "datasets.jsonl"
    entry = json.loads(catalog.read_text(encoding="utf-8"))
    entry["source"]["id"] = "unknown-source"
    catalog.write_text(json.dumps(entry, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(KODFCError, match="분류체계 참조"):
        _service(repository_root)


@pytest.mark.parametrize(
    "relative_path",
    [
        Path("catalog/datasets.jsonl"),
        Path("catalog/sources.yaml"),
        Path("catalog/taxonomy.yaml"),
    ],
    ids=["catalog", "sources", "taxonomy"],
)
def test_catalog_symlink_cannot_escape_repository(
    repository_root: Path,
    relative_path: Path,
) -> None:
    original = repository_root / relative_path
    external = repository_root.parent / f"{repository_root.name}-{original.name}"
    original.replace(external)
    original.symlink_to(external)

    with pytest.raises(KODFCError, match="REPOSITORY_INVALID"):
        _service(repository_root)


@pytest.mark.parametrize("location", ["document", "source"])
def test_sources_unknown_fields_are_rejected_without_exposure(
    repository_root: Path,
    location: str,
) -> None:
    sources_path = repository_root / "catalog" / "sources.yaml"
    sources = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    secret = "SOURCE-SECRET-MUST-NOT-RETURN"
    if location == "document":
        sources["internal_api_key"] = secret
    else:
        sources["sources"][0]["internal_api_key"] = secret
    sources_path.write_text(yaml.safe_dump(sources, allow_unicode=True), encoding="utf-8")

    with pytest.raises(KODFCError, match="REPOSITORY_INVALID") as captured:
        _service(repository_root)

    rendered = str(captured.value)
    assert secret not in rendered
    assert str(sources_path) not in rendered


def test_taxonomy_unknown_fields_are_rejected_without_exposure(
    repository_root: Path,
) -> None:
    taxonomy_path = repository_root / "catalog" / "taxonomy.yaml"
    taxonomy = yaml.safe_load(taxonomy_path.read_text(encoding="utf-8"))
    secret = "TAXONOMY-SECRET-MUST-NOT-RETURN"
    taxonomy["private_note"] = secret
    taxonomy_path.write_text(yaml.safe_dump(taxonomy, allow_unicode=True), encoding="utf-8")

    with pytest.raises(KODFCError, match="REPOSITORY_INVALID") as captured:
        _service(repository_root)

    rendered = str(captured.value)
    assert secret not in rendered
    assert str(taxonomy_path) not in rendered


def test_sources_normalization_uses_the_same_file_snapshot(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sources_path = repository_root / "catalog" / "sources.yaml"
    external = repository_root.parent / f"{repository_root.name}-outside-sources.yaml"
    secret = "SOURCE-SECRET-MUST-NOT-RETURN"
    external_document = yaml.safe_load(sources_path.read_text(encoding="utf-8"))
    external_document["internal_api_key"] = secret
    external.write_text(
        yaml.safe_dump(external_document, allow_unicode=True),
        encoding="utf-8",
    )
    original_loader = repository_module.load_yaml_document
    swapped = False

    def replace_after_snapshot(
        path: Path,
        *,
        max_bytes: int = repository_module.MAX_CARD_BYTES,
        content: str | None = None,
    ) -> object:
        nonlocal swapped
        document = original_loader(path, max_bytes=max_bytes, content=content)
        if path.name == "sources.yaml" and not swapped:
            swapped = True
            sources_path.unlink()
            sources_path.symlink_to(external)
        return document

    monkeypatch.setattr(repository_module, "load_yaml_document", replace_after_snapshot)

    service = _service(repository_root)
    public_metadata = service.get_taxonomy()
    serialized = json.dumps(public_metadata, ensure_ascii=False)

    assert set(public_metadata["sources"]) == {"schema_version", "sources"}
    assert all(
        set(item) == {"id", "name", "homepage", "kind"}
        for item in public_metadata["sources"]["sources"]
    )
    assert secret not in serialized
    assert str(external) not in serialized


@pytest.mark.parametrize("replacement_kind", ["regular", "symlink"])
def test_catalog_validation_and_service_use_the_same_snapshot(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    replacement_kind: str,
) -> None:
    catalog = repository_root / "catalog" / "datasets.jsonl"
    external = repository_root.parent / f"{repository_root.name}-outside-catalog.jsonl"
    secret = "CATALOG-SECRET-MUST-NOT-RETURN"
    external.write_text(
        json.dumps(
            {
                "dataset_id": "leak-record",
                "source": {"id": "aihub"},
                "domains": [],
                "modalities": [],
                "tasks": [],
                "raw_secret": secret,
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    original_parser = repository_module.parse_and_validate_catalog_content

    def replace_after_snapshot(
        content: str,
    ) -> tuple[list[dict[str, object]], ValidationReport]:
        entries, report = original_parser(content)
        catalog.unlink()
        if replacement_kind == "symlink":
            catalog.symlink_to(external)
        else:
            catalog.write_text(external.read_text(encoding="utf-8"), encoding="utf-8")
        return entries, report

    monkeypatch.setattr(
        repository_module,
        "parse_and_validate_catalog_content",
        replace_after_snapshot,
    )

    service = _service(repository_root)
    result = service.search_datasets()

    assert result["total"] == 1
    assert result["items"][0]["dataset_id"] == "example-korean-text"
    assert secret not in json.dumps(result, ensure_ascii=False)
    with pytest.raises(KODFCError, match="DATASET_NOT_FOUND"):
        service.get_dataset("leak-record")


def test_missing_card_is_isolated_as_repository_issue(repository_root: Path) -> None:
    (repository_root / "cards" / "community" / "example-korean-text.yaml").unlink()
    service = _service(repository_root)

    report = service.validate_repository()

    assert not report.is_valid
    assert report.linked_card_count == 1
    assert report.valid_card_count == 0
    with pytest.raises(KODFCError, match="CARD_NOT_AVAILABLE"):
        service.get_fitness_card("example-korean-text")


def test_unlinked_card_is_reported_as_repository_issue(repository_root: Path) -> None:
    catalog_path = repository_root / "catalog" / "datasets.jsonl"
    entry = json.loads(catalog_path.read_text(encoding="utf-8"))
    entry.pop("card_path")
    catalog_path.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

    service = _service(repository_root)
    report = service.validate_repository()

    assert not report.is_valid
    assert report.linked_card_count == 0
    assert report.valid_card_count == 0
    assert any(
        issue.location == "cards/community/example-korean-text.yaml"
        and "연결되지 않은" in issue.message
        for issue in report.issues
    )
    with pytest.raises(KODFCError, match="CARD_NOT_AVAILABLE"):
        service.get_fitness_card("example-korean-text")


def test_card_dataset_id_must_match_catalog(repository_root: Path) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["dataset_id"] = "different-dataset"
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")
    service = _service(repository_root)

    with pytest.raises(KODFCError, match="일치하지 않습니다"):
        service.get_fitness_card("example-korean-text")
    assert not service.validate_repository().is_valid


def test_card_symlink_cannot_escape_cards_root(repository_root: Path) -> None:
    original = repository_root / "cards" / "community" / "example-korean-text.yaml"
    external = repository_root / "outside-card.yaml"
    original.replace(external)
    original.symlink_to(external)
    service = _service(repository_root)

    with pytest.raises(KODFCError, match="CARD_PATH_INVALID"):
        service.get_fitness_card("example-korean-text")


@pytest.mark.parametrize("replacement_kind", ["regular", "symlink"])
def test_card_validation_and_return_use_the_same_snapshot(
    repository_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    replacement_kind: str,
) -> None:
    service = _service(repository_root)
    target = repository_root / "cards" / "community" / "example-korean-text.yaml"
    external = repository_root.parent / f"{repository_root.name}-outside-card.yaml"
    secret = "CARD-SECRET-MUST-NOT-RETURN"
    external.write_text(
        f"dataset_id: example-korean-text\nraw_secret: {secret}\n",
        encoding="utf-8",
    )
    original_parser = repository_module.parse_and_validate_card_content
    swapped = False

    def replace_after_snapshot(
        content: str,
        *,
        suffix: str,
        error_location: str = "$",
    ) -> tuple[object | None, ValidationReport]:
        nonlocal swapped
        document, report = original_parser(
            content,
            suffix=suffix,
            error_location=error_location,
        )
        if not swapped:
            swapped = True
            target.unlink()
            if replacement_kind == "symlink":
                target.symlink_to(external)
            else:
                target.write_text(external.read_text(encoding="utf-8"), encoding="utf-8")
        return document, report

    monkeypatch.setattr(
        repository_module,
        "parse_and_validate_card_content",
        replace_after_snapshot,
    )

    card = service.get_fitness_card("example-korean-text")
    status = service.get_catalog_status()
    serialized_status = json.dumps(status, ensure_ascii=False)

    assert card["dataset_id"] == "example-korean-text"
    assert "raw_secret" not in card
    assert not status["is_valid"]
    assert secret not in serialized_status
    assert str(external) not in serialized_status


def test_empty_catalog_reports_existing_card_as_orphan(repository_root: Path) -> None:
    (repository_root / "catalog" / "datasets.jsonl").write_text("", encoding="utf-8")
    service = _service(repository_root)

    assert service.search_datasets() == {
        "items": [],
        "total": 0,
        "offset": 0,
        "limit": 20,
    }
    status = service.get_catalog_status()
    assert status["dataset_count"] == 0
    assert not status["is_valid"]
    assert status["issue_count"] == 1


def test_repository_api_rejects_card_with_unsafe_local_artifact_reference(
    repository_root: Path,
) -> None:
    card_path = repository_root / "cards" / "community" / "example-korean-text.yaml"
    card = yaml.safe_load(card_path.read_text(encoding="utf-8"))
    card["review"]["evidence"].append(
        {
            "id": "local-profile",
            "type": "local_profile",
            "description": "저장소 밖 경로를 가리키는 잘못된 근거",
            "uri": "/private/profile.json",
            "sha256": "a" * 64,
        }
    )
    card_path.write_text(yaml.safe_dump(card, allow_unicode=True), encoding="utf-8")
    service = _service(repository_root)

    with pytest.raises(KODFCError, match="CARD_INVALID"):
        service.get_fitness_card("example-korean-text")

    status = service.get_catalog_status()
    assert not status["is_valid"]
    assert status["valid_card_count"] == 0


def test_search_default_limit_never_exceeds_max_results(repository_root: Path) -> None:
    assert _service(repository_root, max_results=1).search_datasets()["limit"] == 1
    assert _service(repository_root, max_results=50).search_datasets()["limit"] == 20
