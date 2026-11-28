# 설치와 연결

Python 3.12 이상과 [uv](https://docs.astral.sh/uv/)가 필요하다. 아직 PyPI에 게시하지 않았으므로
저장소를 받아 설치한다(게시 뒤에는 `uvx --from "kodfc[hf]" kodfc-mcp …`로 바로 실행할 수 있다).

```bash
git clone https://github.com/PyTorchKR/KoDFC.git && cd KoDFC   # 비공개인 동안은 접근 권한 필요
uv tool install ".[hf]"      # kodfc, kodfc-mcp 명령을 설치
```

## 1. 인증키 설정 (사용자가 터미널에서)

```bash
kodfc auth set data-go-kr    # 공공데이터포털
kodfc auth set aihub         # AI Hub
kodfc auth set kosis         # KOSIS
kodfc auth set huggingface   # Hugging Face (공개하려면 쓰기 권한 토큰)
kodfc auth status
```

키는 화면에 보이지 않게 입력받아 `~/.config/kodfc/secrets.toml`(소유자만 읽기)에 저장한다.
환경변수(`DATA_GO_KR_KEY`, `AIHUB_APIKEY`, `KOSIS_API_KEY`, `HF_TOKEN`)가 있으면 그 값을 먼저 쓴다.
필요한 제공처만 설정하면 된다. Hugging Face 공개 자료 검색은 토큰 없이도 된다.

## 2. MCP 서버 연결

Claude Code:

```bash
claude mcp add kodfc -- kodfc-mcp \
  --workspace ~/kodfc-workspace \
  --data-root mydata=/path/to/my/data \
  --enable network,download
```

Codex(`~/.codex/config.toml`):

```toml
[mcp_servers.kodfc]
command = "kodfc-mcp"
args = ["--workspace", "~/kodfc-workspace", "--enable", "network,download"]
```

호스트가 `PATH`를 물려받지 않으면 `command`에 `kodfc-mcp`의 절대경로(`which kodfc-mcp`)를 쓴다.
이 스킬 폴더(`skills/kodfc`)는 호스트의 스킬 폴더에 복사한다(Claude Code: `~/.claude/skills/kodfc`).

## 3. 시작 인자

| 인자 | 뜻 |
|---|---|
| `--workspace DIR` | 받은 자료·보고서·공개 계획을 두는 작업공간 |
| `--data-root 이름=경로` | 분석할 본인 데이터 폴더. 통계만 에이전트에 전달 |
| `--data-root 이름=경로:preview` | 열 이름·앞부분 행·라벨 값도 에이전트에 보여 줌 |
| `--enable network,download,publish` | 켤 권한. 기본은 `network`만. `all`·`none`도 가능 |
| `--max-download-bytes N` | 내려받기 한 번의 상한(기본 2GiB) |
| `--repository-root DIR` / `--inventory-index DIR` | 카탈로그 조회 도구도 함께 켬(선택) |
| `--index-verification cached\|always` | 수집 색인 전체 지문 대조. 기본 `cached`는 파일이 그대로면 건너뜀 |

수집 색인을 함께 쓰는 경우 처음 한 번 `kodfc mcp verify-index --inventory-index DIR`을 터미널에서
실행해 두면(수 GB 색인은 1분 안팎), 이후 서버 시작이 1초 안팎으로 줄어든다. 이 단계를 건너뛰면 첫
서버 시작이 호스트의 대기 시간을 넘겨 실패할 수 있다.

민감한 데이터는 `:preview` 없이 등록한다. 그러면 에이전트(와 그 뒤의 LLM)에는 건수·결측률 같은
통계만 전달되고 원문 값과 열 이름은 해시로 가려진다.
