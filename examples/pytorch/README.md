# PyTorch CPU 예제

두 예제는 AIHub가 공개한 JSON 필드 구조와 크기·dtype·label 계약을 CPU에서 회귀 검사하기 위한 것입니다. 저장소에는 완전 합성 fixture만 포함하며, 승인이나 로그인이 필요한 원본·샘플·파생 데이터는 포함하지 않습니다.

```bash
uv sync --all-groups --extra pytorch --frozen
uv run --frozen --extra pytorch pytest tests/pytorch
```

`torch`는 `pytorch` 선택 의존성에만 있습니다. 기본 `uv sync --all-groups`와 기본 wheel 설치에서는 설치하지 않으며 CLI, 프로파일러와 MCP도 이를 import하지 않습니다. CI는 기본 wheel을 새 환경에 설치해 `torch`가 없음을 검사하고, 별도 Ubuntu·Python 3.12 job에서 위 CPU 테스트를 실행합니다.

현재 예제는 공개 구조에 대한 합성 계약 검사입니다. 카드에는 존재하는 코드를
`planned` artifact로 연결하지만, 실제 데이터 실행 결과·실행 환경 기록·사람 검토가
없으므로 `loader_verified`나 로드맵 수량으로 산정하지 않습니다.
