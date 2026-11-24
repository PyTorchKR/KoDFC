"""KODFC 카탈로그를 노출하는 로컬 읽기 전용 MCP 실험판 (응답 계약 v0.2)."""

# 도구 인자 annotation이 설정값(max_results·분류체계)을 담도록 지연 평가를 쓰지 않는다.
import json
import os
from collections.abc import Callable, Collection, Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ResourceNotFoundError, ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from kodfc import __version__
from kodfc.catalog_backend import (
    CATALOG_STATUSES,
    CATALOG_TIERS,
    DEFAULT_RESULT_LIMIT,
    MAX_QUERY_LENGTH,
    CatalogBackend,
    open_catalog_backend,
)
from kodfc.cli_parser import KoreanArgumentParser
from kodfc.errors import KODFCError
from kodfc.inventory_index import InventoryIndexConfig
from kodfc.mcp_budget import (
    OMITTED_KEY,
    PROVIDER_METADATA_POINTER,
    RESPONSE_CHAR_BUDGET,
    RESPONSE_TOKEN_BUDGET,
    dataset_part,
    fit_entry,
)
from kodfc.mcp_contract import (
    MCP_CONTRACT_VERSION,
    RESOURCE_TEMPLATES,
    SEARCH_VIEWS,
    CatalogStatus,
    SearchPage,
    TaxonomyDocument,
    catalog_status,
    local_input_template,
    search_page,
    tool_error_text,
    usage_guide,
)
from kodfc.mcp_workbench import WORKBENCH_INSTRUCTIONS, register_workbench_tools
from kodfc.repository import DATASET_ID_PATTERN, RepositoryConfig
from kodfc.schema_store import (
    available_schemas,
    latest_schema_version,
    load_schema,
    schema_versions,
)
from kodfc.workbench import (
    Workbench,
    WorkbenchConfig,
    parse_capabilities,
)
from kodfc.workspace import add_index_arguments, add_workbench_arguments, parse_data_root

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
_NOT_FOUND_CODES = frozenset({"DATASET_NOT_FOUND", "INVALID_DATASET_ID", "CARD_NOT_AVAILABLE"})
_MAX_LISTED_CHOICES = 20

INSTRUCTIONS = (
    f"KODFC 읽기 전용 MCP 응답 계약 v{MCP_CONTRACT_VERSION}. "
    "1) search_datasets로 후보를 찾습니다. 기본 view=summary는 요약만 주며, "
    "다음 페이지는 응답의 next_offset을 offset으로 넘깁니다(has_more=false면 끝). "
    "2) get_dataset으로 출처·접근 조건·라이선스 원문을, get_fitness_card로 검토 수준·근거·"
    "한계를 확인합니다. 3) unknown, not_assessed 또는 카드에 없는 내용은 추정하지 마세요. "
    "4) 사용자가 확보한 파일을 로컬에서 처리하려면 리소스 "
    "kodfc://datasets/{dataset_id}/local-input-template로 계약을 채우고, 사용자 승인 뒤 "
    "MCP 밖의 kodfc workflow CLI로 실행합니다. MCP는 파일을 읽거나 실행하지 않습니다. "
    '5) 도구 오류 본문은 {"error": {"code", "message", "retryable", "next_action"}} JSON입니다. '
    f"6) 응답은 약 {RESPONSE_TOKEN_BUDGET:,}토큰(추정)·{RESPONSE_CHAR_BUDGET:,}자 이하로 맞춥니다. "
    "검색 페이지가 limit보다 "
    "적으면(size_limited=true) next_offset으로 이어 봅니다. 큰 항목의 provider_metadata 일부는 "
    f'{{"{OMITTED_KEY}": {{"pointer", ...}}}}로 생략되며, get_dataset에 그 pointer를 넘겨 '
    "나눠 봅니다. license·access 등 판단 필드는 생략하지 않습니다. "
    "7) 리소스 URI 템플릿: "
    + ", ".join(uri for uri, _ in RESOURCE_TEMPLATES)
    + ". 목록에 템플릿이 보이지 않는 클라이언트는 kodfc://guide를 읽습니다."
)


def create_mcp_server(
    config: RepositoryConfig | InventoryIndexConfig | None = None,
    workbench: Workbench | None = None,
    *,
    backend: CatalogBackend | None = None,
) -> MCPServer[None]:
    """카탈로그 조회 도구와 워크벤치 도구 중 설정된 것을 등록한 MCP 서버를 만든다."""

    if config is None and workbench is None:
        raise KODFCError("SERVER_NOT_CONFIGURED: 카탈로그 또는 작업공간 중 하나는 지정해야 합니다.")
    parts = []
    if config is not None:
        parts.append(INSTRUCTIONS)
    if workbench is not None:
        parts.append(WORKBENCH_INSTRUCTIONS)
    server: MCPServer[None] = MCPServer(
        "kodfc",
        title="KODFC Dataset Workbench" if workbench is not None else "KODFC Dataset Discovery",
        description=(
            "한국 공개 데이터셋 검색·적합성 검토·로컬 분석·공개 도구"
            if workbench is not None
            else "한국 공공 AI 데이터셋 카탈로그와 Fitness Card 읽기 전용 조회"
        ),
        instructions=" ".join(parts),
        version=__version__,
    )
    if config is not None:
        # 이미 연 백엔드가 있으면 다시 열지 않는다(수집 색인은 여는 데 전체 검증이 들 수 있다).
        _register_catalog(server, config, backend or open_catalog_backend(config))
    if workbench is not None:
        register_workbench_tools(server, workbench)
    return server


def _register_catalog(
    server: MCPServer[None],
    config: RepositoryConfig | InventoryIndexConfig,
    service: CatalogBackend,
) -> None:
    """읽기 전용 카탈로그 도구 6개와 리소스·prompt를 등록한다."""

    # 입력 스키마가 실제로 받는 값을 알리도록 기동 시 분류체계와 스키마 목록을 고정한다.
    taxonomy = service.get_taxonomy()
    source_ids = _source_ids(taxonomy)
    modalities = _taxonomy_values(taxonomy, "modalities")
    tasks = _taxonomy_values(taxonomy, "tasks")
    domains = _taxonomy_values(taxonomy, "domains")
    access_types = _access_types()
    schema_names = list(available_schemas())
    default_limit = min(DEFAULT_RESULT_LIMIT, config.max_results)

    # 범위는 스키마로 알리고, 범위 밖 값은 서비스가 INVALID_LIMIT·INVALID_OFFSET으로 거부한다.
    limit_type = Annotated[
        int | None,
        Field(
            description=f"반환할 최대 항목 수. 1~{config.max_results}, 생략 시 {default_limit}",
            json_schema_extra={"minimum": 1, "maximum": config.max_results},
        ),
    ]
    offset_type = Annotated[
        int,
        Field(
            description="건너뛸 항목 수(0 이상). 이전 응답의 next_offset을 그대로 넘깁니다.",
            json_schema_extra={"minimum": 0},
        ),
    ]
    query_type = Annotated[
        str | None,
        Field(
            description=(
                "dataset_id·이름·설명·도메인·태스크에 대한 대소문자 무시 부분 문자열 검색어"
                f"(최대 {MAX_QUERY_LENGTH}자). 띄어쓰기도 그대로 비교합니다."
            ),
            json_schema_extra={"maxLength": MAX_QUERY_LENGTH},
        ),
    ]
    source_type = Annotated[
        str | None, _choice_field("제공처 ID(get_taxonomy의 sources)", source_ids)
    ]
    modality_type = Annotated[str | None, _choice_field("모달리티", modalities)]
    task_type = Annotated[str | None, _choice_field("AI 태스크", tasks)]
    access_type_type = Annotated[
        str | None, _choice_field("접근 조건(catalog 스키마의 access.type)", access_types)
    ]
    domain_type = Annotated[str | None, _choice_field("도메인", domains)]
    status_type = Annotated[str | None, _choice_field("카탈로그 항목 상태", list(CATALOG_STATUSES))]
    tier_type = Annotated[
        str | None,
        _choice_field(
            "카탈로그 0.2.0 계층(inventory: 제공처 목록 발견용, curated: 분류·검토 범위를 "
            "정한 항목). 0.1.0 항목에는 계층이 없어 이 필터에 걸리지 않습니다",
            list(CATALOG_TIERS),
        ),
    ]
    has_card_type = Annotated[
        bool | None,
        Field(description="true면 Fitness Card가 연결된 항목만, false면 없는 항목만"),
    ]
    language_type = Annotated[
        str | None,
        Field(description="BCP 47 언어 태그(예: ko, en, und)"),
    ]
    # 별칭($ref) 대신 enum을 인라인으로 노출해 클라이언트가 바로 읽게 한다.
    view_type = Annotated[
        Literal["summary", "full"],
        Field(
            description=(
                "summary는 dataset_id·이름·출처·상태·접근 유형·라이선스명·분류·갱신일·카드 유무만, "
                "full은 카탈로그 항목 전체를 반환합니다. full은 응답 상한 때문에 한 페이지에 "
                "적게 담길 수 있습니다."
            )
        ),
    ]
    dataset_id_type = Annotated[
        str,
        Field(
            description="search_datasets가 돌려준 dataset_id",
            json_schema_extra={"pattern": DATASET_ID_PATTERN.pattern},
        ),
    ]
    pointer_type = Annotated[
        str | None,
        Field(
            description=(
                f"생략하면 항목 전체. 응답의 {OMITTED_KEY}.pointer(JSON Pointer, "
                f"{PROVIDER_METADATA_POINTER}로 시작)를 넘기면 그 값만 나눠 반환합니다."
            ),
            json_schema_extra={"maxLength": 2048, "pattern": "^/provider_metadata(/.*)?$"},
        ),
    ]
    part_offset_type = Annotated[
        int,
        Field(
            description=(
                "pointer와 함께 쓰는 시작 위치(배열은 원소, 객체는 키 순서, 문자열은 글자). "
                "이전 응답의 next_offset을 그대로 넘깁니다."
            ),
            json_schema_extra={"minimum": 0},
        ),
    ]
    schema_name_type = Annotated[
        str,
        Field(description="스키마 이름", json_schema_extra={"enum": schema_names}),
    ]
    all_versions = sorted({v for name in schema_names for v in schema_versions(name)})
    version_listing = "; ".join(
        f"{name}: {', '.join(schema_versions(name))}" for name in schema_names
    )
    schema_version_type = Annotated[
        str | None,
        Field(
            description="스키마 버전(생략 시 최신). 문서의 schema_version과 같은 버전을 고릅니다",
            json_schema_extra={"enum": [*all_versions, None]},
        ),
    ]

    @server.tool(
        name="search_datasets",
        description=(
            "검색어와 출처·모달리티·태스크·도메인·언어·접근 조건·상태·카드 유무로 "
            "데이터셋을 검색합니다. "
            "결과는 카탈로그 순서이며 total·next_offset·has_more로 페이지를 이어 갑니다. "
            "응답 크기 상한에 닿으면 limit보다 적게 담고 size_limited=true가 됩니다. "
            "판단에 쓰는 상세는 get_dataset·get_fitness_card로 확인하세요."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def search_datasets(
        query: query_type = None,
        source: source_type = None,
        modality: modality_type = None,
        task: task_type = None,
        language: language_type = None,
        access_type: access_type_type = None,
        domain: domain_type = None,
        status: status_type = None,
        has_card: has_card_type = None,
        tier: tier_type = None,
        offset: offset_type = 0,
        limit: limit_type = None,
        view: view_type = "summary",
    ) -> SearchPage:
        def run() -> SearchPage:
            _check_choice("source", source, source_ids)
            _check_choice("modality", modality, modalities)
            _check_choice("task", task, tasks)
            _check_choice("access_type", access_type, access_types)
            _check_choice("domain", domain, domains)
            _check_choice("status", status, CATALOG_STATUSES)
            _check_choice("tier", tier, CATALOG_TIERS)
            if view not in SEARCH_VIEWS:
                raise KODFCError("INVALID_FILTER: view는 summary 또는 full이어야 합니다.")
            result = service.search_datasets(
                query=query,
                source=source or None,
                modality=modality or None,
                task=task or None,
                language=language or None,
                access_type=access_type or None,
                domain=domain or None,
                status=status or None,
                has_card=has_card,
                tier=tier or None,
                offset=offset,
                limit=limit,
            )
            return search_page(result, view=view)

        return _tool_call(run)

    @server.tool(
        name="get_dataset",
        description=(
            "dataset_id로 검증된 카탈로그 항목 전체를 조회합니다. "
            "구조는 get_schema('catalog') 또는 리소스 kodfc://schemas/catalog를 따릅니다. "
            f"응답이 약 {RESPONSE_TOKEN_BUDGET:,}토큰(추정)이나 "
            f"{RESPONSE_CHAR_BUDGET:,}자를 넘으면 provider_metadata의 큰 값만 "
            f'{{"{OMITTED_KEY}": {{"pointer", "type", "length", "approx_tokens"}}}}로 바꾸고, '
            "다른 필드는 그대로 둡니다. 생략된 값은 같은 dataset_id와 그 pointer로 다시 "
            "호출하면 value·total·next_offset으로 나눠 받습니다."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_dataset(
        dataset_id: dataset_id_type,
        pointer: pointer_type = None,
        offset: part_offset_type = 0,
    ) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            entry = service.get_dataset(dataset_id)
            if not pointer:
                if offset:
                    raise KODFCError("INVALID_OFFSET: offset은 pointer와 함께만 씁니다.")
                return fit_entry(entry)
            part = dataset_part(
                entry, contract_version=MCP_CONTRACT_VERSION, pointer=pointer, offset=offset
            )
            return dict(part)

        return _tool_call(run)

    @server.tool(
        name="get_fitness_card",
        description=(
            "dataset_id에 연결되고 구조·무결성 검사를 통과한 Fitness Card를 조회합니다. "
            "카드가 없으면 CARD_NOT_AVAILABLE 오류입니다. 구조는 get_schema('fitness-card')를 "
            "따릅니다."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_fitness_card(dataset_id: dataset_id_type) -> dict[str, Any]:
        return _tool_call(lambda: service.get_fitness_card(dataset_id))

    @server.tool(
        name="get_catalog_status",
        description=(
            "카탈로그 항목 수, 카드 연결·검증 수, 무결성 문제와 응답 계약 버전을 조회합니다. "
            "schema_version은 이 상태 응답 형식의 버전이며, 항목·카드의 스키마 버전은 각 문서의 "
            "schema_version을 봅니다."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_catalog_status() -> CatalogStatus:
        return _tool_call(lambda: catalog_status(service.get_catalog_status()))

    @server.tool(
        name="get_schema",
        description=(
            "KODFC가 배포하는 JSON Schema를 이름과 버전으로 조회합니다. 버전을 생략하면 최신 "
            "버전이며, 각 문서는 자신의 schema_version에 맞는 스키마를 따릅니다. "
            f"지원 이름과 버전: {version_listing}"
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_schema(name: schema_name_type, version: schema_version_type = None) -> dict[str, Any]:
        return _tool_call(lambda: service.get_schema(name, version))

    @server.tool(
        name="get_taxonomy",
        description=(
            "KODFC 제공처와 도메인·모달리티·태스크 분류체계를 조회합니다. "
            "search_datasets의 source·modality·task 값은 여기 있는 값만 받습니다."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
        structured_output=True,
    )
    def get_taxonomy() -> TaxonomyDocument:
        def run() -> TaxonomyDocument:
            document = service.get_taxonomy()
            return {"sources": document["sources"], "taxonomy": document["taxonomy"]}

        return _tool_call(run)

    @server.resource(
        "kodfc://status",
        name="catalog-status",
        description="KODFC 카탈로그와 카드 연결 상태",
        mime_type="application/json",
    )
    def status_resource() -> str:
        return _json_text(catalog_status(service.get_catalog_status()))

    @server.resource(
        "kodfc://schemas/catalog",
        name="catalog-schema",
        description=_schema_resource_description("KODFC 메타데이터 카탈로그", "catalog"),
        mime_type="application/schema+json",
    )
    def catalog_schema_resource() -> str:
        return _json_text(service.get_schema("catalog"))

    @server.resource(
        "kodfc://schemas/fitness-card",
        name="fitness-card-schema",
        description=_schema_resource_description("KODFC Fitness Card", "fitness-card"),
        mime_type="application/schema+json",
    )
    def fitness_card_schema_resource() -> str:
        return _json_text(service.get_schema("fitness-card"))

    @server.resource(
        "kodfc://schemas/profile-report",
        name="profile-report-schema",
        description=_schema_resource_description(
            "KODFC 로컬 프로파일링 집계 보고서", "profile-report"
        ),
        mime_type="application/schema+json",
    )
    def profile_report_schema_resource() -> str:
        return _json_text(service.get_schema("profile-report"))

    @server.resource(
        "kodfc://guide",
        name="usage-guide",
        description=(
            "도구 사용 순서, 리소스 URI 템플릿("
            + ", ".join(uri for uri, _ in RESOURCE_TEMPLATES)
            + "), 응답 크기 상한과 pointer 나눠 보기, 오류 형식 안내"
        ),
        mime_type="application/json",
    )
    def guide_resource() -> str:
        return _json_text(usage_guide())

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
        description=RESOURCE_TEMPLATES[0][1],
        mime_type="application/json",
    )
    def dataset_resource(dataset_id: str) -> str:
        try:
            return _json_text(fit_entry(service.get_dataset(dataset_id)))
        except KODFCError as error:
            raise _resource_error(error) from None

    @server.resource(
        "kodfc://datasets/{dataset_id}/local-input-template",
        name="local-input-template",
        description=RESOURCE_TEMPLATES[2][1],
        mime_type="application/json",
    )
    def local_input_template_resource(dataset_id: str) -> str:
        try:
            return _json_text(local_input_template(service.get_dataset(dataset_id)))
        except KODFCError as error:
            raise _resource_error(error) from None

    @server.resource(
        "kodfc://cards/{dataset_id}",
        name="fitness-card",
        description=RESOURCE_TEMPLATES[1][1],
        mime_type="application/json",
    )
    def card_resource(dataset_id: str) -> str:
        try:
            return _json_text(service.get_fitness_card(dataset_id))
        except KODFCError as error:
            raise _resource_error(error) from None

    @server.prompt(
        name="plan_dataset_selection",
        description=(
            "KODFC 근거를 확인하며 프로젝트용 데이터셋 후보를 검토하는 절차. 인자는 모두 선택이며, "
            "명령 뒤에 쓴 문장 전체를 목표·제약으로 해석합니다."
        ),
    )
    def plan_dataset_selection(project_goal: str = "", constraints: str = "") -> str:
        return (
            f"프로젝트 목표(전달된 인자): {project_goal or '(없음)'}\n"
            f"제약조건(전달된 인자): {constraints or '(없음)'}\n"
            "일부 클라이언트는 prompt 인자를 공백 단위로 잘라 앞 단어만 넘깁니다. 사용자가 이 "
            "명령과 함께 쓴 문장이 대화에 있으면 그 전체를 목표와 제약으로 해석하세요. 목표가 "
            "비어 있거나 불분명하면 검색 전에 사용자에게 목표를 한 번 물어보세요.\n\n"
            "1. search_datasets로 조건에 맞는 후보를 제한된 수로 찾습니다. 기본 요약 응답을 쓰고, "
            "필요하면 next_offset으로 다음 페이지를 봅니다.\n"
            "2. get_dataset으로 원 제공처, 접근 조건, 라이선스 상태와 확인 날짜를 봅니다.\n"
            "3. get_fitness_card로 실제 검토 수준, 근거, 한계와 PyTorch 검증 상태를 봅니다. "
            "CARD_NOT_AVAILABLE이면 검토되지 않은 후보로 표시합니다.\n"
            "4. unknown·not_assessed 항목은 추정하지 말고 추가 확인이 필요하다고 표시합니다.\n"
            "5. 추천이 아니라 근거가 확인된 후보 목록과 선택 시 주의사항을 제시합니다.\n"
            "6. 사용자가 이미 확보한 파일을 로컬에서 프로파일하려면 "
            "kodfc://datasets/{dataset_id}/local-input-template을 읽어 빈 칸을 사용자와 함께 "
            "채우고, 사용자가 권한을 확인한 경우에만 kodfc workflow CLI로 실행하도록 안내합니다."
        )


def run_mcp_server(
    config: RepositoryConfig | InventoryIndexConfig | None = None,
    workbench: Workbench | None = None,
    *,
    backend: CatalogBackend | None = None,
) -> None:
    """MCP 서버를 로컬 stdio 전송으로 실행한다."""

    create_mcp_server(config, workbench, backend=backend).run()


def _tool_call[T](operation: Callable[[], T]) -> T:
    """KODFC 오류를 v0.2 오류 JSON으로 바꿔 MCP 도구 오류로 낸다."""

    try:
        return operation()
    except KODFCError as error:
        raise ToolError(tool_error_text(error)) from None


def _choice_field(description: str, values: Sequence[str]) -> Any:
    """허용 값을 enum으로 알리는 선택 필터 설정. null(필터 없음)도 허용한다."""

    return Field(description=description, json_schema_extra={"enum": [*values, None]})


def _check_choice(name: str, value: str | None, allowed: Collection[str]) -> None:
    if not value or value in allowed:
        return
    listed = sorted(allowed)
    choices = ", ".join(listed[:_MAX_LISTED_CHOICES])
    if len(listed) > _MAX_LISTED_CHOICES:
        choices += f" 외 {len(listed) - _MAX_LISTED_CHOICES}개"
    raise KODFCError(f"INVALID_FILTER: {name} 값이 분류체계에 없습니다. 허용 값: {choices}")


def _source_ids(taxonomy: dict[str, Any]) -> list[str]:
    sources = taxonomy.get("sources", {}).get("sources", [])
    return sorted(
        source["id"]
        for source in sources
        if isinstance(source, dict) and isinstance(source.get("id"), str)
    )


def _taxonomy_values(taxonomy: dict[str, Any], field: str) -> list[str]:
    values = taxonomy.get("taxonomy", {}).get(field, [])
    return [value for value in values if isinstance(value, str)]


def _access_types() -> list[str]:
    schema = load_schema("catalog")
    values = schema["properties"]["access"]["properties"]["type"]["enum"]
    return [value for value in values if isinstance(value, str)]


def _schema_resource_description(label: str, name: str) -> str:
    return f"{label} JSON Schema(최신 v{latest_schema_version(name)})"


def _json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _resource_error(error: KODFCError) -> ResourceError:
    if error.code in _NOT_FOUND_CODES:
        return ResourceNotFoundError(str(error))
    return ResourceError("KODFC 리소스의 구조·무결성 검증에 실패했습니다.")


def build_workbench(args: Any, catalog: CatalogBackend | None = None) -> Workbench | None:
    """시작 인자로 워크벤치를 만든다. ``--workspace``가 없으면 ``None``."""

    workspace = args.workspace or os.environ.get("KODFC_WORKSPACE")
    if not workspace:
        if args.data_root or args.enable:
            raise KODFCError(
                "WORKSPACE_REQUIRED: --data-root와 --enable은 --workspace와 함께 씁니다."
            )
        return None
    config = WorkbenchConfig(
        workspace_root=Path(workspace),
        data_roots=tuple(parse_data_root(value) for value in args.data_root),
        capabilities=parse_capabilities(args.enable),
        max_download_bytes=args.max_download_bytes,
    )
    return Workbench(config, catalog=catalog)


def main(argv: Sequence[str] | None = None) -> int:
    """``kodfc-mcp`` 진입점."""

    parser = KoreanArgumentParser(
        prog="kodfc-mcp",
        description=(
            "KODFC MCP 서버를 stdio로 실행합니다. --workspace를 주면 워크벤치 도구가, "
            "--repository-root나 --inventory-index를 주면 카탈로그 조회 도구가 켜집니다."
        ),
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
    add_index_arguments(parser)
    add_workbench_arguments(parser)
    args = parser.parse_args(argv)
    repository_root = args.repository_root or os.environ.get("KODFC_REPOSITORY_ROOT")
    has_workspace = bool(args.workspace or os.environ.get("KODFC_WORKSPACE"))
    if not repository_root and not args.inventory_index and not has_workspace:
        parser.error("--workspace, --repository-root, --inventory-index 중 하나는 지정해야 합니다.")

    try:
        config: RepositoryConfig | InventoryIndexConfig | None = None
        if args.inventory_index:
            config = InventoryIndexConfig(
                Path(args.inventory_index),
                args.max_results,
                verification=args.index_verification,
            )
        elif repository_root:
            config = RepositoryConfig(Path(str(repository_root)), args.max_results)
        backend = open_catalog_backend(config) if config is not None else None
        run_mcp_server(config, build_workbench(args, backend), backend=backend)
    except (KODFCError, ValueError) as error:
        parser.exit(2, f"오류: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
