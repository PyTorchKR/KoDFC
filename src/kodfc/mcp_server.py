"""KODFC 카탈로그를 노출하는 로컬 읽기 전용 MCP 실험판."""

# 도구 인자 annotation이 설정값(max_results)을 담도록 지연 평가를 쓰지 않는다.
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError
from mcp.types import ToolAnnotations
from pydantic import Field

from kodfc import __version__
from kodfc.cli_parser import KoreanArgumentParser
from kodfc.errors import KODFCError
from kodfc.inventory_index import IndexedCatalogService, InventoryIndexConfig
from kodfc.repository import DEFAULT_RESULT_LIMIT, DatasetCatalogService, RepositoryConfig

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)


def create_mcp_server(config: RepositoryConfig | InventoryIndexConfig) -> MCPServer[None]:
    """명시적으로 주입된 저장소를 사용하는 MCP 서버를 생성한다."""

    service = (
        IndexedCatalogService(config)
        if isinstance(config, InventoryIndexConfig)
        else DatasetCatalogService(config)
    )
    server: MCPServer[None] = MCPServer(
        "kodfc",
        title="KODFC Dataset Discovery",
        description="한국 공공 AI 데이터셋 카탈로그와 Fitness Card 읽기 전용 조회",
        instructions=(
            "공식 출처와 검토 수준을 확인한 뒤 데이터셋을 선택하세요. "
            "unknown, not_assessed 또는 카드에 없는 내용은 추정하지 마세요."
        ),
        version=__version__,
    )

    # 범위는 스키마로 알리고, 범위 밖 값은 서비스가 INVALID_LIMIT·INVALID_OFFSET으로 거부한다.
    limit_type = Annotated[
        int | None,
        Field(
            description=(
                f"반환할 최대 항목 수. 1~{config.max_results}, "
                f"생략 시 {min(DEFAULT_RESULT_LIMIT, config.max_results)}"
            ),
            json_schema_extra={"minimum": 1, "maximum": config.max_results},
        ),
    ]
    offset_type = Annotated[
        int,
        Field(description="건너뛸 항목 수(0 이상)", json_schema_extra={"minimum": 0}),
    ]

    @server.tool(
        name="search_datasets",
        description=("검색어와 출처·모달리티·태스크·언어·접근 조건으로 데이터셋을 검색합니다."),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def search_datasets(
        query: str | None = None,
        source: str | None = None,
        modality: str | None = None,
        task: str | None = None,
        language: str | None = None,
        access_type: str | None = None,
        offset: offset_type = 0,
        limit: limit_type = None,
    ) -> dict[str, Any]:
        try:
            return service.search_datasets(
                query=query,
                source=source,
                modality=modality,
                task=task,
                language=language,
                access_type=access_type,
                offset=offset,
                limit=limit,
            )
        except KODFCError as error:
            raise ValueError(str(error)) from None

    @server.tool(
        name="get_dataset",
        description="dataset_id로 검증된 카탈로그 항목을 조회합니다.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_dataset(dataset_id: str) -> dict[str, Any]:
        try:
            return service.get_dataset(dataset_id)
        except KODFCError as error:
            raise ValueError(str(error)) from None

    @server.tool(
        name="get_fitness_card",
        description="dataset_id에 연결되고 구조·무결성 검사를 통과한 Fitness Card를 조회합니다.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_fitness_card(dataset_id: str) -> dict[str, Any]:
        try:
            return service.get_fitness_card(dataset_id)
        except KODFCError as error:
            raise ValueError(str(error)) from None

    @server.tool(
        name="get_catalog_status",
        description="카탈로그 항목과 연결된 Fitness Card의 무결성 상태를 조회합니다.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_catalog_status() -> dict[str, Any]:
        return service.get_catalog_status()

    @server.tool(
        name="get_schema",
        description=(
            "KODFC가 배포하는 이름 기반 JSON Schema v0.1을 조회합니다. "
            "지원 이름은 CLI의 `kodfc schema list`로 확인합니다."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_schema(name: str) -> dict[str, Any]:
        try:
            return service.get_schema(name)
        except KODFCError as error:
            raise ValueError(str(error)) from None

    @server.tool(
        name="get_taxonomy",
        description="KODFC 제공처와 도메인·모달리티·태스크 분류체계를 조회합니다.",
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_taxonomy() -> dict[str, Any]:
        return service.get_taxonomy()

    @server.resource(
        "kodfc://status",
        name="catalog-status",
        description="KODFC 카탈로그와 카드 연결 상태",
        mime_type="application/json",
    )
    def status_resource() -> str:
        return _json_text(service.get_catalog_status())

    @server.resource(
        "kodfc://schemas/catalog",
        name="catalog-schema",
        description="KODFC 메타데이터 카탈로그 JSON Schema v0.1",
        mime_type="application/schema+json",
    )
    def catalog_schema_resource() -> str:
        return _json_text(service.get_schema("catalog"))

    @server.resource(
        "kodfc://schemas/fitness-card",
        name="fitness-card-schema",
        description="KODFC Fitness Card JSON Schema v0.1",
        mime_type="application/schema+json",
    )
    def fitness_card_schema_resource() -> str:
        return _json_text(service.get_schema("fitness-card"))

    @server.resource(
        "kodfc://schemas/profile-report",
        name="profile-report-schema",
        description="KODFC 로컬 프로파일링 집계 보고서 JSON Schema v0.1",
        mime_type="application/schema+json",
    )
    def profile_report_schema_resource() -> str:
        return _json_text(service.get_schema("profile-report"))

    @server.resource(
        "kodfc://taxonomy",
        name="taxonomy",
        description="KODFC 데이터 출처와 분류체계",
        mime_type="application/json",
    )
    def taxonomy_resource() -> str:
        return _json_text(service.get_taxonomy())

    @server.resource(
        "kodfc://datasets/{dataset_id}",
        name="dataset",
        description="dataset_id로 조회하는 카탈로그 항목",
        mime_type="application/json",
    )
    def dataset_resource(dataset_id: str) -> str:
        try:
            return _json_text(service.get_dataset(dataset_id))
        except KODFCError as error:
            raise _resource_error(error) from None

    @server.resource(
        "kodfc://cards/{dataset_id}",
        name="fitness-card",
        description="dataset_id에 연결되고 구조·무결성 검사를 통과한 Fitness Card",
        mime_type="application/json",
    )
    def card_resource(dataset_id: str) -> str:
        try:
            return _json_text(service.get_fitness_card(dataset_id))
        except KODFCError as error:
            raise _resource_error(error) from None

    @server.prompt(
        name="plan_dataset_selection",
        description="KODFC 근거를 확인하며 프로젝트용 데이터셋 후보를 검토하는 절차",
    )
    def plan_dataset_selection(project_goal: str, constraints: str = "") -> str:
        return (
            f"프로젝트 목표: {project_goal}\n"
            f"제약조건: {constraints or '별도 제약조건 없음'}\n\n"
            "1. search_datasets로 조건에 맞는 후보를 제한된 수로 찾습니다.\n"
            "2. get_dataset으로 원 제공처, 접근 조건, 라이선스 상태와 확인 날짜를 봅니다.\n"
            "3. get_fitness_card로 실제 검토 수준, 근거, 한계와 PyTorch 검증 상태를 봅니다.\n"
            "4. unknown·not_assessed 항목은 추정하지 말고 추가 확인이 필요하다고 표시합니다.\n"
            "5. 추천이 아니라 근거가 확인된 후보 목록과 선택 시 주의사항을 제시합니다."
        )

    return server


def run_mcp_server(config: RepositoryConfig | InventoryIndexConfig) -> None:
    """MCP 서버를 로컬 stdio 전송으로 실행한다."""

    create_mcp_server(config).run()


def _json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _resource_error(error: KODFCError) -> ResourceError:
    message = str(error)
    if message.startswith(("DATASET_NOT_FOUND:", "INVALID_DATASET_ID:", "CARD_NOT_AVAILABLE:")):
        return ResourceNotFoundError(message)
    return ResourceError("KODFC 리소스의 구조·무결성 검증에 실패했습니다.")


def main(argv: Sequence[str] | None = None) -> int:
    """``kodfc-mcp`` 진입점."""

    parser = KoreanArgumentParser(
        prog="kodfc-mcp",
        description="KODFC 읽기 전용 MCP 실험판을 stdio로 실행합니다.",
    )
    location = parser.add_mutually_exclusive_group()
    location.add_argument(
        "--repository-root",
        help="catalog/와 cards/가 있는 KODFC 저장소 루트",
    )
    location.add_argument("--inventory-index", help="완료 manifest가 있는 로컬 수집 색인 디렉터리")
    parser.add_argument(
        "--max-results",
        type=int,
        default=50,
        help="검색 1회 최대 결과 수(기본 50, 최대 100)",
    )
    args = parser.parse_args(argv)
    repository_root = args.repository_root or os.environ.get("KODFC_REPOSITORY_ROOT")
    if not repository_root and not args.inventory_index:
        parser.error(
            "--repository-root, --inventory-index 또는 KODFC_REPOSITORY_ROOT를 지정해야 합니다."
        )

    try:
        config = (
            InventoryIndexConfig(Path(args.inventory_index), args.max_results)
            if args.inventory_index
            else RepositoryConfig(Path(str(repository_root)), args.max_results)
        )
        run_mcp_server(config)
    except (KODFCError, ValueError) as error:
        parser.exit(2, f"오류: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
