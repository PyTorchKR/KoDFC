"""KODFC 명령줄 인터페이스."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING, Literal, cast

from kodfc import __version__
from kodfc.cli_parser import KoreanArgumentParser
from kodfc.errors import KODFCError
from kodfc.program.roadmap_plan import ROADMAP_MONTHS
from kodfc.schema_store import available_schemas, schema_text

if TYPE_CHECKING:
    from kodfc.catalog_backend import CatalogBackend
    from kodfc.collector_workflow import CollectionWorkflowResult
    from kodfc.repository import DatasetCatalogService, RepositoryConfig
    from kodfc.validation import ValidationReport

CommandHandler = Callable[[argparse.Namespace], int]


def _print_report(report: ValidationReport, *, label: str) -> int:
    if report.is_valid:
        print(f"✓ {label}: 유효합니다. 검사 항목 {report.checked_items}개")
        return 0

    print(f"✗ {label}: 문제 {len(report.issues)}개", file=sys.stderr)
    for issue in report.issues:
        print(f"  - {issue.location}: {issue.message}", file=sys.stderr)
    return 1


def _schema_list(_: argparse.Namespace) -> int:
    for name in available_schemas():
        print(name)
    return 0


def _schema_show(args: argparse.Namespace) -> int:
    print(schema_text(cast(str, args.name), cast(str | None, args.schema_version)), end="")
    return 0


def _catalog_migrate(args: argparse.Namespace) -> int:
    from kodfc.migration import migrate_catalog_file

    result = migrate_catalog_file(
        Path(cast(str, args.path)), Path(cast(str, args.output)), tier=args.tier
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _card_migrate(args: argparse.Namespace) -> int:
    from kodfc.migration import migrate_card_file

    result = migrate_card_file(
        Path(cast(str, args.path)), Path(cast(str, args.catalog)), Path(cast(str, args.output))
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _catalog_validate(args: argparse.Namespace) -> int:
    from kodfc.validation import validate_catalog_file

    path = Path(cast(str, args.path))
    return _print_report(validate_catalog_file(path), label=str(path))


def _catalog_search(args: argparse.Namespace) -> int:
    from kodfc.catalog import load_catalog, search_catalog

    path = Path(cast(str, args.path))
    entries = load_catalog(path)
    matches = search_catalog(
        entries,
        query=cast(str | None, args.query),
        source=cast(str | None, args.source),
        modality=cast(str | None, args.modality),
        task=cast(str | None, args.task),
        language=cast(str | None, args.language),
    )
    for entry in matches:
        print(json.dumps(entry, ensure_ascii=False))
    print(f"검색 결과: {len(matches)}개", file=sys.stderr)
    return 0


def _catalog_collect(args: argparse.Namespace) -> int:
    from kodfc.collector_workflow import collect_from_files

    result = collect_from_files(
        Path(cast(str, args.input)),
        Path(cast(str, args.config)),
        collected_at=cast(date, args.collected_at),
        existing_catalog_path=(
            Path(cast(str, args.existing_catalog)) if args.existing_catalog is not None else None
        ),
        allow_partial=cast(bool, args.allow_partial),
    )
    return _emit_collection_result(result, args)


def _catalog_collect_aihub(args: argparse.Namespace) -> int:
    from kodfc.collector_workflow import collect_aihub_snapshot_from_file
    from kodfc.collectors import AIHubSnapshotFormat

    result = collect_aihub_snapshot_from_file(
        Path(cast(str, args.input)),
        input_format=cast(AIHubSnapshotFormat, args.input_format),
        collected_at=cast(date, args.collected_at),
        existing_catalog_path=(
            Path(cast(str, args.existing_catalog)) if args.existing_catalog is not None else None
        ),
        allow_partial=cast(bool, args.allow_partial),
    )
    return _emit_collection_result(result, args)


def _catalog_collect_nia_aihub(args: argparse.Namespace) -> int:
    from kodfc.collector_workflow import collect_nia_aihub_catalog_from_file

    result = collect_nia_aihub_catalog_from_file(
        Path(cast(str, args.input)),
        collected_at=cast(date, args.collected_at),
        input_encoding=cast(Literal["utf-8-sig", "cp949"], args.input_encoding),
        existing_catalog_path=(
            Path(cast(str, args.existing_catalog)) if args.existing_catalog is not None else None
        ),
        allow_partial=cast(bool, args.allow_partial),
    )
    return _emit_collection_result(result, args)


def _catalog_link_card(args: argparse.Namespace) -> int:
    from kodfc.catalog_links import link_card_in_catalog

    output = Path(cast(str, args.output))
    link_card_in_catalog(
        Path(cast(str, args.path)),
        output,
        dataset_id=cast(str, args.dataset_id),
        card_path=cast(str, args.card_path),
    )
    print(f"카드 연결 카탈로그 생성: {output}", file=sys.stderr)
    return 0


def _emit_collection_result(
    result: CollectionWorkflowResult,
    args: argparse.Namespace,
) -> int:
    if result.errors:
        print(
            f"주의: {len(result.errors)}개 오류를 제외하고 "
            f"{len(result.entries)}개 항목을 생성했습니다.",
            file=sys.stderr,
        )
        for error in result.errors:
            location = f" record={error.record_index}" if error.record_index is not None else ""
            print(f"  - {error.code}{location}: {error.message}", file=sys.stderr)

    output = cast(str | None, args.output)
    if output is None:
        print(result.jsonl, end="")
    else:
        from kodfc.collector_workflow import write_catalog_jsonl

        write_catalog_jsonl(Path(output), result.jsonl)
        print(f"수집 결과: {len(result.entries)}개 항목", file=sys.stderr)
    return 0


def _card_validate(args: argparse.Namespace) -> int:
    from kodfc.validation import validate_card_file

    path = Path(cast(str, args.path))
    return _print_report(validate_card_file(path), label=str(path))


def _card_init(args: argparse.Namespace) -> int:
    from kodfc.card_template import (
        attach_profile_report_to_draft,
        create_card_draft,
        default_card_path,
        write_card_draft,
    )

    service = _repository_service(args)
    entry = service.get_dataset(cast(str, args.dataset_id))
    draft = create_card_draft(
        entry,
        reviewer=cast(str, args.reviewer),
        reviewed_at=cast(date, args.reviewed_at),
    )
    if args.profile_report is not None:
        draft = attach_profile_report_to_draft(
            draft,
            repository_root=service.root,
            report_path=cast(str, args.profile_report),
        )
    target = default_card_path(service.root, entry)
    write_card_draft(target, draft, force=cast(bool, args.force))
    relative_target = target.relative_to(service.root).as_posix()
    print(relative_target)
    if entry.get("card_path") != relative_target:
        print(
            "주의: 생성한 카드를 카탈로그 항목의 card_path에 연결한 뒤 "
            "`kodfc repository status --repository-root .`를 실행하세요.",
            file=sys.stderr,
        )
    return 0


def _profile(args: argparse.Namespace) -> int:
    from kodfc.profile_output import ProfileOutputFormat, render_profile, write_profile_output
    from kodfc.profilers import ProfileConfig, profile_path

    sample_size = cast(int, args.sample_size)
    configured_label_limit = cast(int | None, args.max_label_values)
    max_label_values = (
        configured_label_limit if configured_label_limit is not None else min(100, sample_size)
    )
    try:
        config = ProfileConfig(
            allowed_root=Path(cast(str, args.allowed_root)),
            max_files=cast(int, args.max_files),
            max_total_bytes=cast(int, args.max_total_bytes),
            max_file_bytes=cast(int, args.max_file_bytes),
            max_records=cast(int, args.max_records),
            sample_size=sample_size,
            seed=cast(int, args.seed),
            label_column=cast(str | None, args.label_column),
            max_label_values=max_label_values,
            include_label_values=cast(bool, args.include_label_values),
            has_header=cast(bool, args.has_header),
            include_column_names=cast(bool, args.include_column_names),
            max_columns=cast(int, args.max_columns),
            max_column_name_length=cast(int, args.max_column_name_length),
        )
    except ValueError as error:
        raise KODFCError(f"PROFILE_CONFIG_INVALID: {error}") from None

    report = profile_path(
        Path(cast(str, args.input)),
        config=config,
        dataset_id=cast(str | None, args.dataset_id),
    )
    output_format = cast(ProfileOutputFormat, args.output_format)
    content = render_profile(report, config=config, output_format=output_format)
    output = cast(str | None, args.output)
    if output is None:
        print(content, end="" if content.endswith("\n") else "\n")
    else:
        write_profile_output(
            Path(output),
            content,
            force=cast(bool, args.force),
            protected_input=config.allowed_root / report.input_path,
        )
        print(
            f"프로파일링 결과: 파일 {report.file_count}개, "
            f"레코드 {report.record_count}개 → {output}",
            file=sys.stderr,
        )
    return 0


def _repository_config(args: argparse.Namespace) -> RepositoryConfig:
    from kodfc.repository import RepositoryConfig

    try:
        return RepositoryConfig(
            repository_root=Path(cast(str, args.repository_root)),
            max_results=cast(int, getattr(args, "max_results", 50)),
        )
    except ValueError as error:
        # 설정 범위 오류는 traceback과 절대경로 대신 사용법 오류(종료 코드 2)로 보고한다.
        raise KODFCError(f"INVALID_MAX_RESULTS: {error}") from None


def _repository_service(args: argparse.Namespace) -> DatasetCatalogService:
    from kodfc.repository import DatasetCatalogService

    return DatasetCatalogService(_repository_config(args))


def _repository_status(args: argparse.Namespace) -> int:
    status = _repository_service(args).get_catalog_status()
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if bool(status["is_valid"]) else 1


def _repository_audit(args: argparse.Namespace) -> int:
    report = _repository_service(args).audit_repository()
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.is_valid else 1


def _repository_search(args: argparse.Namespace) -> int:
    result = _repository_service(args).search_datasets(
        query=cast(str | None, args.query),
        source=cast(str | None, args.source),
        modality=cast(str | None, args.modality),
        task=cast(str | None, args.task),
        language=cast(str | None, args.language),
        access_type=cast(str | None, args.access_type),
        domain=cast(str | None, args.domain),
        status=cast(str | None, args.status),
        has_card=cast(bool | None, args.has_card),
        tier=cast(str | None, args.tier),
        offset=cast(int, args.offset),
        limit=cast(int | None, args.limit),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _repository_get_dataset(args: argparse.Namespace) -> int:
    entry = _repository_service(args).get_dataset(cast(str, args.dataset_id))
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    return 0


def _repository_get_card(args: argparse.Namespace) -> int:
    card = _repository_service(args).get_fitness_card(cast(str, args.dataset_id))
    print(json.dumps(card, ensure_ascii=False, indent=2))
    return 0


def _evidence_status(args: argparse.Namespace) -> int:
    from kodfc.program.program_evidence import validate_program_evidence

    report = validate_program_evidence(Path(cast(str, args.repository_root)))
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.is_valid else 1


def _analysis_candidates_status(args: argparse.Namespace) -> int:
    from kodfc.program.analysis_candidates import validate_analysis_candidates

    report = validate_analysis_candidates(Path(cast(str, args.repository_root)))
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.is_valid else 1


def _remote_ci_status(args: argparse.Namespace) -> int:
    from kodfc.program.remote_ci import validate_remote_ci_matrix

    report = validate_remote_ci_matrix(Path(cast(str, args.repository_root)))
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.is_valid else 1


def _release_evidence_status(args: argparse.Namespace) -> int:
    from kodfc.program.release_evidence import validate_release_evidence

    report = validate_release_evidence(Path(cast(str, args.repository_root)))
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2, sort_keys=True))
    if cast(bool, args.strict_publication):
        return 0 if report.strict_publication_success else 1
    return 0 if report.is_valid else 1


def _roadmap_readiness(args: argparse.Namespace) -> int:
    from kodfc.program.roadmap_readiness import evaluate_roadmap_readiness

    report = evaluate_roadmap_readiness(Path(cast(str, args.repository_root)))
    payload = report.as_dict()
    requested_month = cast(str | None, args.month)
    if requested_month is None:
        print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if report.is_ready else 1

    requested_gate = next(gate for gate in report.gates if gate.month == requested_month)
    requested_gate_ready = report.is_valid and requested_gate.ready
    payload["requested_gate"] = requested_month
    payload["requested_gate_ready"] = requested_gate_ready
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if requested_gate_ready else 1


def _workflow(args: argparse.Namespace) -> int:
    from kodfc.cpu_baseline import load_cpu_contract
    from kodfc.local_input import load_input_contract
    from kodfc.local_workflow import LocalWorkflow

    workflow = LocalWorkflow(Path(args.job_root))
    if args.workflow_command == "plan":
        contract = load_input_contract(Path(args.contract))
        entry = _plan_catalog(args).get_dataset(contract.dataset_id)
        model = load_cpu_contract(Path(args.model_contract)) if args.model_contract else None
        result = workflow.plan(
            contract,
            allowed_root=Path(args.allowed_root),
            catalog_entry=entry,
            model_contract=model,
            action=args.action,
        )
    elif args.workflow_command == "run":
        result = workflow.run(args.job_id, authorized=args.allow_local_processing)
    elif args.workflow_command == "list":
        print(json.dumps(workflow.list_jobs(), ensure_ascii=False, indent=2))
        return 0
    elif args.workflow_command == "result":
        result = workflow.result(args.job_id)
    else:
        actions = {
            "status": workflow.status,
            "cancel": workflow.cancel,
            "retry": workflow.retry,
        }
        result = actions[args.workflow_command](args.job_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result["status"] == "failed" else 0


def _plan_catalog(args: argparse.Namespace) -> CatalogBackend:
    """workflow plan이 계약을 대조할 카탈로그. MCP와 같은 저장소나 수집 색인을 연다."""
    from kodfc.catalog_backend import open_catalog_backend
    from kodfc.inventory_index import InventoryIndexConfig

    if args.inventory_index:
        return open_catalog_backend(InventoryIndexConfig(Path(args.inventory_index)))
    return open_catalog_backend(_repository_config(args))


def _mcp_serve(args: argparse.Namespace) -> int:
    from kodfc.catalog_backend import open_catalog_backend
    from kodfc.inventory_index import InventoryIndexConfig
    from kodfc.mcp_server import build_workbench, run_mcp_server
    from kodfc.repository import RepositoryConfig

    config: RepositoryConfig | InventoryIndexConfig | None = None
    try:
        if args.inventory_index:
            config = InventoryIndexConfig(
                Path(args.inventory_index),
                args.max_results,
                verification=args.index_verification,
            )
        elif args.repository_root or os.environ.get("KODFC_REPOSITORY_ROOT"):
            root = args.repository_root or os.environ["KODFC_REPOSITORY_ROOT"]
            config = RepositoryConfig(Path(root), args.max_results)
    except ValueError as error:
        raise KODFCError(f"INVALID_MAX_RESULTS: {error}") from None
    has_workspace = bool(getattr(args, "workspace", None) or os.environ.get("KODFC_WORKSPACE"))
    if config is None and not has_workspace:
        raise KODFCError(
            "SERVER_NOT_CONFIGURED: --workspace, --repository-root, --inventory-index 중 하나는 "
            "지정해야 합니다."
        )
    backend = open_catalog_backend(config) if config is not None else None
    if args.mcp_command == "verify-index":
        # 전체 검증을 한 번 끝내 기록을 남긴다. 이후 서버 시작은 이 기록으로 빨라진다.
        status = backend.get_catalog_status() if backend is not None else {}
        print(f"색인 검증을 마쳤습니다. 항목 {status.get('dataset_count', 0):,}개.")
        return 0
    run_mcp_server(config, build_workbench(args, backend), backend=backend)
    return 0


def _auth(args: argparse.Namespace) -> int:
    """제공처 인증키를 설정·확인·삭제한다. 키는 인자로 받지 않고 화면에 다시 쓰지 않는다."""

    import getpass

    from kodfc.secrets import SecretStore

    store = SecretStore()
    if args.auth_command == "status":
        statuses = [item.to_dict() for item in store.status()]
        if args.json:
            print(json.dumps(statuses, ensure_ascii=False, indent=2))
            return 0
        for item in statuses:
            state = f"설정됨({item['source']})" if item["configured"] else "없음"
            print(f"{item['provider']:<12} {state:<12} 발급 안내: {item['issue_url']}")
        return 0
    if args.auth_command == "remove":
        removed = store.remove(args.provider)
        print("저장된 키를 지웠습니다." if removed else "설정 파일에 저장된 키가 없습니다.")
        return 0
    try:
        if sys.stdin.isatty():
            value = getpass.getpass(f"{args.provider} 인증키(입력 내용은 보이지 않습니다): ")
        else:
            value = sys.stdin.readline()
    except (EOFError, KeyboardInterrupt):
        raise KODFCError("INVALID_SECRET: 입력이 취소됐습니다. 저장하지 않았습니다.") from None
    store.set(args.provider, value)
    print(f"{args.provider} 인증키를 저장했습니다(소유자만 읽을 수 있는 설정 파일).")
    return 0


def _add_repository_root(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--repository-root",
        required=True,
        help="catalog/와 cards/가 있는 KODFC 저장소 루트",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = KoreanArgumentParser(
        prog="kodfc",
        description="한국 공공 AI 데이터셋 카탈로그와 Fitness Card를 관리합니다.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="버전을 출력하고 종료합니다.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    schema = commands.add_parser("schema", help="스키마 조회")
    schema_commands = schema.add_subparsers(dest="schema_command", required=True)
    schema_list = schema_commands.add_parser("list", help="사용 가능한 스키마 목록")
    schema_list.set_defaults(handler=_schema_list)
    schema_show = schema_commands.add_parser("show", help="JSON Schema 출력")
    schema_show.add_argument("name", choices=available_schemas())
    schema_show.add_argument("--schema-version", help="출력할 스키마 버전(생략 시 최신, 예: 0.1.0)")
    schema_show.set_defaults(handler=_schema_show)

    catalog = commands.add_parser("catalog", help="메타데이터 카탈로그 관리")
    catalog_commands = catalog.add_subparsers(dest="catalog_command", required=True)
    catalog_validate = catalog_commands.add_parser("validate", help="JSONL 카탈로그 검증")
    catalog_validate.add_argument("path")
    catalog_validate.set_defaults(handler=_catalog_validate)

    catalog_search = catalog_commands.add_parser("search", help="카탈로그 검색")
    catalog_search.add_argument("path")
    catalog_search.add_argument("--query", help="이름·설명·도메인 검색어")
    catalog_search.add_argument("--source", help="출처 ID")
    catalog_search.add_argument("--modality", help="데이터 모달리티")
    catalog_search.add_argument("--task", help="AI 태스크")
    catalog_search.add_argument("--language", help="BCP 47 언어 태그")
    catalog_search.set_defaults(handler=_catalog_search)

    catalog_collect = catalog_commands.add_parser(
        "collect",
        help="로컬 JSON·CSV 메타데이터를 mapping 설정으로 정규화",
    )
    catalog_collect.add_argument("input", help="로컬 JSON 또는 CSV 일반 파일")
    catalog_collect.add_argument("--config", required=True, help="YAML mapping config 일반 파일")
    catalog_collect.add_argument(
        "--collected-at",
        required=True,
        type=_iso_date,
        help="수집 기준일(YYYY-MM-DD)",
    )
    catalog_collect.add_argument("--output", help="JSONL 출력 파일(기본 stdout)")
    catalog_collect.add_argument(
        "--existing-catalog",
        help="중복 검사에 사용할 기존 JSONL 카탈로그",
    )
    catalog_collect.add_argument(
        "--allow-partial",
        action="store_true",
        help="일부 레코드가 실패해도 검증된 항목 출력",
    )
    catalog_collect.set_defaults(handler=_catalog_collect)

    catalog_collect_aihub = catalog_commands.add_parser(
        "collect-aihub",
        help="저장된 AIHub 고정 형식 JSON·CSV snapshot을 오프라인 정규화",
    )
    catalog_collect_aihub.add_argument("input", help="로컬 AIHub snapshot 일반 파일")
    catalog_collect_aihub.add_argument(
        "--format",
        dest="input_format",
        required=True,
        choices=("json", "csv"),
        help="snapshot 파일 형식",
    )
    catalog_collect_aihub.add_argument(
        "--collected-at",
        required=True,
        type=_iso_date,
        help="수집 기준일(YYYY-MM-DD)",
    )
    catalog_collect_aihub.add_argument("--output", help="JSONL 출력 파일(기본 stdout)")
    catalog_collect_aihub.add_argument(
        "--existing-catalog",
        help="중복 검사에 사용할 기존 JSONL 카탈로그",
    )
    catalog_collect_aihub.add_argument(
        "--allow-partial",
        action="store_true",
        help="일부 레코드가 실패해도 검증된 항목 출력",
    )
    catalog_collect_aihub.set_defaults(handler=_catalog_collect_aihub)

    catalog_collect_nia_aihub = catalog_commands.add_parser(
        "collect-nia-aihub",
        help="NIA 공공데이터포털의 공식 AIHub 데이터셋 정보 CSV를 오프라인 정규화",
    )
    catalog_collect_nia_aihub.add_argument("input", help="로컬 NIA AIHub 카탈로그 CSV 일반 파일")
    catalog_collect_nia_aihub.add_argument(
        "--encoding",
        dest="input_encoding",
        choices=("utf-8-sig", "cp949"),
        default="utf-8-sig",
        help="입력 문자 인코딩(기본 utf-8-sig; 제공처는 인코딩을 명시하지 않음)",
    )
    catalog_collect_nia_aihub.add_argument(
        "--collected-at",
        required=True,
        type=_iso_date,
        help="수집 기준일(YYYY-MM-DD)",
    )
    catalog_collect_nia_aihub.add_argument("--output", help="JSONL 출력 파일(기본 stdout)")
    catalog_collect_nia_aihub.add_argument(
        "--existing-catalog",
        help="중복 검사에 사용할 기존 JSONL 카탈로그",
    )
    catalog_collect_nia_aihub.add_argument(
        "--allow-partial",
        action="store_true",
        help="일부 레코드가 실패해도 검증된 항목 출력",
    )
    catalog_collect_nia_aihub.set_defaults(handler=_catalog_collect_nia_aihub)

    catalog_link_card = catalog_commands.add_parser(
        "link-card",
        help="검증된 카탈로그 항목에 카드 상대경로를 연결한 새 JSONL 생성",
    )
    catalog_link_card.add_argument("path", help="검증할 입력 JSONL 카탈로그")
    catalog_link_card.add_argument("--dataset-id", required=True)
    catalog_link_card.add_argument(
        "--card-path",
        required=True,
        help="cards/<source-id>/<dataset-id>.yaml 형식의 저장소 상대경로",
    )
    catalog_link_card.add_argument(
        "--output",
        required=True,
        help="기존 파일을 덮어쓰지 않고 생성할 새 JSONL",
    )
    catalog_link_card.set_defaults(handler=_catalog_link_card)

    catalog_migrate = catalog_commands.add_parser(
        "migrate",
        help="0.1.0 카탈로그를 0.2.0 새 JSONL로 변환(입력은 바꾸지 않음)",
    )
    catalog_migrate.add_argument("path", help="검증할 입력 JSONL 카탈로그")
    catalog_migrate.add_argument(
        "--tier",
        required=True,
        choices=("inventory", "curated"),
        help="모든 항목에 붙일 계층. 추정하지 않으므로 반드시 지정합니다.",
    )
    catalog_migrate.add_argument(
        "--output", required=True, help="기존 파일을 덮어쓰지 않고 생성할 새 JSONL"
    )
    catalog_migrate.set_defaults(handler=_catalog_migrate)

    card = commands.add_parser("card", help="Fitness Card 관리")
    card_commands = card.add_subparsers(dest="card_command", required=True)
    card_validate = card_commands.add_parser("validate", help="YAML/JSON 카드 검증")
    card_validate.add_argument("path")
    card_validate.set_defaults(handler=_card_validate)

    card_migrate = card_commands.add_parser(
        "migrate",
        help="0.1.0 카드를 기준 카탈로그 항목과 연결한 0.2.0 새 YAML로 변환",
    )
    card_migrate.add_argument("path", help="변환할 YAML/JSON 카드")
    card_migrate.add_argument(
        "--catalog", required=True, help="카드가 기준으로 삼을 카탈로그 JSONL"
    )
    card_migrate.add_argument("--output", required=True, help="덮어쓰지 않고 생성할 새 YAML 카드")
    card_migrate.set_defaults(handler=_card_migrate)

    card_init = card_commands.add_parser(
        "init",
        help="검증된 카탈로그 항목에서 metadata 수준 카드 초안 생성",
    )
    _add_repository_root(card_init)
    card_init.add_argument("--dataset-id", required=True)
    card_init.add_argument("--reviewer", required=True)
    card_init.add_argument(
        "--reviewed-at",
        type=_iso_date,
        default=date.today(),
        help="초안 생성일(YYYY-MM-DD, 기본 오늘)",
    )
    card_init.add_argument(
        "--profile-report",
        help=("reports/profiles/<dataset-id>/ 아래의 검증된 공개용 JSON/YAML report를 초안에 연결"),
    )
    card_init.add_argument("--force", action="store_true", help="기존 초안 덮어쓰기")
    card_init.set_defaults(handler=_card_init)

    profile = commands.add_parser(
        "profile",
        help="허용한 로컬 루트 안의 JSONL·CSV·TSV·TXT를 읽기 전용 분석",
    )
    profile.add_argument("input", help="허용 루트 기준 상대경로 또는 그 안의 절대경로")
    profile.add_argument(
        "--allowed-root",
        required=True,
        help="분석 접근을 허용할 기존 로컬 디렉터리",
    )
    profile.add_argument(
        "--output-format",
        choices=("json", "yaml", "markdown"),
        default="json",
    )
    profile.add_argument("--output", help="보고서 출력 파일(기본 stdout)")
    profile.add_argument(
        "--force",
        action="store_true",
        help="교체 요청(분석 입력 보호 모드에서는 기존 파일을 덮어쓰지 않음)",
    )
    profile.add_argument("--sample-size", type=_positive_int, default=1_000)
    profile.add_argument("--seed", type=int, default=0)
    profile.add_argument(
        "--dataset-id",
        help="보고서를 KODFC 카탈로그 dataset_id에 연결",
    )
    profile.add_argument("--label-column")
    profile.add_argument(
        "--max-label-values",
        type=_positive_int,
        help="라벨 집계 최대 항목 수(기본 min(100, sample-size))",
    )
    profile.add_argument(
        "--include-label-values",
        action="store_true",
        help="JSON/YAML에 원래 라벨 값 포함(기본은 SHA-256 식별자로 대체)",
    )
    profile.add_argument(
        "--include-column-names",
        action="store_true",
        help="JSON/YAML에 원래 열 이름 포함(기본은 SHA-256 식별자로 대체)",
    )
    profile.add_argument(
        "--no-header",
        action="store_false",
        dest="has_header",
        help="CSV/TSV 첫 행을 헤더가 아닌 데이터로 분석",
    )
    profile.add_argument("--max-files", type=_positive_int, default=1_000)
    profile.add_argument(
        "--max-total-bytes",
        type=_positive_int,
        default=256 * 1024 * 1024,
    )
    profile.add_argument(
        "--max-file-bytes",
        type=_positive_int,
        default=64 * 1024 * 1024,
    )
    profile.add_argument("--max-records", type=_positive_int, default=1_000_000)
    profile.add_argument("--max-columns", type=_positive_int, default=10_000)
    profile.add_argument(
        "--max-column-name-length",
        type=_positive_int,
        default=1_024,
    )
    profile.set_defaults(handler=_profile)

    repository = commands.add_parser("repository", help="KODFC 저장소 통합 조회·검증")
    repository_commands = repository.add_subparsers(
        dest="repository_command",
        required=True,
    )

    repository_status = repository_commands.add_parser(
        "status",
        help="카탈로그와 연결된 카드 상태 확인",
    )
    _add_repository_root(repository_status)
    repository_status.set_defaults(handler=_repository_status)

    repository_audit = repository_commands.add_parser(
        "audit",
        help="구조 상태와 로드맵 목표 인정·제외 항목을 결정적으로 집계",
    )
    _add_repository_root(repository_audit)
    repository_audit.set_defaults(handler=_repository_audit)

    repository_search = repository_commands.add_parser(
        "search",
        help="검증된 저장소에서 데이터셋 검색",
    )
    _add_repository_root(repository_search)
    repository_search.add_argument("--query", help="이름·설명·도메인 검색어")
    repository_search.add_argument("--source", help="출처 ID")
    repository_search.add_argument("--modality", help="데이터 모달리티")
    repository_search.add_argument("--task", help="AI 태스크")
    repository_search.add_argument("--language", help="BCP 47 언어 태그")
    repository_search.add_argument("--access-type", help="접근 조건")
    repository_search.add_argument("--domain", help="도메인")
    repository_search.add_argument("--status", help="카탈로그 항목 상태")
    repository_search.add_argument("--tier", choices=("inventory", "curated"), help="0.2.0 계층")
    repository_search.add_argument(
        "--has-card",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Fitness Card 연결 항목만(--has-card) 또는 미연결 항목만(--no-has-card)",
    )
    repository_search.add_argument("--offset", type=int, default=0)
    repository_search.add_argument(
        "--limit",
        type=int,
        help="결과 수(생략 시 20과 --max-results 중 작은 값)",
    )
    repository_search.add_argument("--max-results", type=int, default=50)
    repository_search.set_defaults(handler=_repository_search)

    repository_get = repository_commands.add_parser(
        "get",
        help="dataset_id로 카탈로그 항목 조회",
    )
    _add_repository_root(repository_get)
    repository_get.add_argument("dataset_id")
    repository_get.set_defaults(handler=_repository_get_dataset)

    repository_card = repository_commands.add_parser(
        "card",
        help="dataset_id에 연결된 Fitness Card 조회",
    )
    _add_repository_root(repository_card)
    repository_card.add_argument("dataset_id")
    repository_card.set_defaults(handler=_repository_get_card)

    evidence = commands.add_parser("evidence", help="지원 프로그램 실행 증거 검증")
    evidence_commands = evidence.add_subparsers(dest="evidence_command", required=True)
    evidence_status = evidence_commands.add_parser(
        "status",
        help="고정 경로의 adapter·외부 사용자·월별 gate·게시 릴리스 증거 확인",
    )
    _add_repository_root(evidence_status)
    evidence_status.set_defaults(handler=_evidence_status)

    evidence_candidates = evidence_commands.add_parser(
        "candidates",
        help="실제 분석 후보와 공개 대체 후보의 접근·이용 조건 ledger 확인",
    )
    _add_repository_root(evidence_candidates)
    evidence_candidates.set_defaults(handler=_analysis_candidates_status)

    evidence_remote_ci = evidence_commands.add_parser(
        "remote-ci",
        help="고정 Linux/macOS x Python 3.12/3.13 원격 CI 증거 확인",
    )
    _add_repository_root(evidence_remote_ci)
    evidence_remote_ci.set_defaults(handler=_remote_ci_status)

    evidence_release = evidence_commands.add_parser(
        "release",
        help="게시 릴리스 ledger 구조와 로컬 재다운로드 snapshot 확인",
    )
    _add_repository_root(evidence_release)
    evidence_release.add_argument(
        "--strict-publication",
        action="store_true",
        help="v0.1.0 tag·remote·재다운로드 dist 실재까지 없으면 실패",
    )
    evidence_release.set_defaults(handler=_release_evidence_status)

    evidence_readiness = evidence_commands.add_parser(
        "readiness",
        help="월별 최소치·선행 gate·최종 공개 readiness 교차 검증",
    )
    _add_repository_root(evidence_readiness)
    evidence_readiness.add_argument(
        "--month",
        choices=ROADMAP_MONTHS,
        help="지정한 월 gate만 종료 코드로 판정(생략 시 최종 v0.1 readiness 판정)",
    )
    evidence_readiness.set_defaults(handler=_roadmap_readiness)

    workflow = commands.add_parser("workflow", help="별도 로컬 프로파일·CPU 작업·취소·재시도")
    workflow_commands = workflow.add_subparsers(dest="workflow_command", required=True)
    for command, help_text in (
        ("plan", "입력 파일을 읽지 않고 작업 계획"),
        ("run", "허용한 로컬 프로파일 또는 CPU 작업 실행"),
        ("status", "경로·원문을 제외한 작업 상태"),
        ("cancel", "작업 취소 또는 결과 게시 취소 요청"),
        ("retry", "종료·실패 작업을 다시 계획"),
        ("list", "작업 폴더의 모든 작업 상태"),
        ("result", "성공한 작업의 비공개 결과를 지문 확인 뒤 출력"),
    ):
        action = workflow_commands.add_parser(command, help=help_text)
        action.add_argument(
            "--job-root", required=True, help="입력 루트 밖의 전용 비공개 작업 폴더"
        )
        action.set_defaults(handler=_workflow)
        if command == "plan":
            plan_location = action.add_mutually_exclusive_group(required=True)
            plan_location.add_argument(
                "--repository-root", help="catalog/와 cards/가 있는 KODFC 저장소 루트"
            )
            plan_location.add_argument(
                "--inventory-index", help="MCP가 조회한 완료 manifest의 로컬 수집 색인 디렉터리"
            )
            action.add_argument("--contract", required=True, help="확보한 입력의 로컬 JSON 계약")
            action.add_argument("--model-contract", help="CPU 실행용 JSON 계약; 생략 시 프로파일")
            action.add_argument("--allowed-root", required=True, help="명시적으로 허용한 입력 폴더")
            action.add_argument(
                "--action",
                choices=("profile", "cpu_baseline"),
                help="작업 종류(생략 시 모델 계약이 있으면 cpu_baseline, 없으면 profile)",
            )
        elif command != "list":
            action.add_argument("--job-id", required=True, help="plan이 반환한 작업 ID")
        if command == "run":
            action.add_argument(
                "--allow-local-processing",
                action="store_true",
                required=True,
                help="이 입력·작업을 로컬에서 처리할 권한을 확인한 경우에만 지정",
            )

    mcp = commands.add_parser("mcp", help="읽기 전용 MCP 실험판")
    mcp_commands = mcp.add_subparsers(dest="mcp_command", required=True)
    mcp_serve = mcp_commands.add_parser("serve", help="로컬 stdio MCP 서버 실행")
    mcp_location = mcp_serve.add_mutually_exclusive_group()
    mcp_location.add_argument(
        "--repository-root", help="catalog/와 cards/가 있는 KODFC 저장소 루트"
    )
    mcp_location.add_argument(
        "--inventory-index", help="완료 manifest가 있는 로컬 수집 색인 디렉터리"
    )
    mcp_serve.add_argument("--max-results", type=int, default=50)
    from kodfc.workspace import add_index_arguments, add_workbench_arguments

    add_index_arguments(mcp_serve)
    add_workbench_arguments(mcp_serve)
    mcp_serve.set_defaults(handler=_mcp_serve)

    from kodfc.secrets import SECRET_ENV_NAMES

    mcp_verify = mcp_commands.add_parser(
        "verify-index",
        help="수집 색인을 한 번 전체 검증해 기록을 남김(이후 서버 시작이 빨라짐)",
    )
    mcp_verify.add_argument(
        "--inventory-index", required=True, help="완료 manifest가 있는 로컬 수집 색인 디렉터리"
    )
    mcp_verify.set_defaults(
        handler=_mcp_serve,
        repository_root=None,
        max_results=50,
        index_verification="cached",
        workspace=None,
        data_root=[],
        enable=None,
    )

    auth = commands.add_parser("auth", help="제공처 인증키 설정·확인·삭제")
    auth_commands = auth.add_subparsers(dest="auth_command", required=True)
    auth_status = auth_commands.add_parser(
        "status", help="제공처별 키 설정 여부(값은 출력하지 않음)"
    )
    auth_status.add_argument("--json", action="store_true", help="JSON으로 출력")
    auth_status.set_defaults(handler=_auth)
    for name, help_text in (
        ("set", "키를 입력받아 사용자 설정 파일에 저장(인자로 받지 않음)"),
        ("remove", "설정 파일에 저장된 키 삭제"),
    ):
        action = auth_commands.add_parser(name, help=help_text)
        action.add_argument("provider", choices=sorted(SECRET_ENV_NAMES))
        action.set_defaults(handler=_auth)

    return parser


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("날짜는 YYYY-MM-DD 형식이어야 합니다.") from error


def _positive_int(value: str) -> int:
    try:
        parsed = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("1 이상의 정수가 필요합니다.") from error
    if parsed < 1:
        raise argparse.ArgumentTypeError("1 이상의 정수가 필요합니다.")
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    """CLI를 실행하고 프로세스 종료 코드를 반환한다."""

    parser = _build_parser()
    args = parser.parse_args(argv)
    handler = cast(CommandHandler, args.handler)
    try:
        return handler(args)
    except KODFCError as error:
        print(f"오류: {error}", file=sys.stderr)
        return 2
