# KODFC repository instructions

## Project scope

- KODFC documents and validates the fitness-for-use of Korean public AI datasets.
- Use Python 3.12 or newer and manage environments and dependencies with `uv`.
- Write user-facing documentation and CLI messages primarily in Korean.
- Keep code identifiers, schema fields, command names, and public Python APIs in English.
- The 2026-11-24 redesign (`docs/redesign-2026-11.md`) is adopted. The MCP server keeps the six
  read-only catalog tools and adds opt-in workbench tools: live provider search with the user's
  own keys, downloads into a workspace, local profiling, problem-fit assessment, and Hugging Face
  publication. Network, download, and publish capabilities are enabled only by server start
  flags.
- Remote transports, in-server LLM calls, GPU jobs, automatic recommendation or ranking, and
  arbitrary-path access stay out of scope.
- Support-program gate code lives in `src/kodfc/program/`. Its acceptance rules are unchanged;
  never generate evidence or acceptance records to make a gate pass.

## Development workflow

- Treat the directory containing `pyproject.toml` as the project root.
- Use repository-relative paths; do not depend on external ChatGPT project-mirror directories.
- Install all development dependencies with `uv sync --all-groups`.
- Before handing off a change, run:
  - `uv run ruff check .`
  - `uv run ruff format --check .`
  - `uv run mypy`
  - `uv run pytest`
- Keep `uv.lock` synchronized with `pyproject.toml`.
- Preserve the `src/kodfc` package layout and add tests for public behavior changes.
- Commit in small steps with Conventional Commit prefixes (`feat`, `fix`, `docs`, `refactor`,
  `test`, `chore`), and review each major feature before moving on.
- Provider connectors are tested with synthetic responses only; never commit real keys or
  recorded responses that contain them.

## Dataset and security rules

- Never commit raw datasets, approved samples, personal information, API keys, or restricted derivatives.
- Prefer official provider pages and other primary sources for catalog and card claims.
- Do not infer unclear license, redistribution, commercial-use, or access conditions.
- Run restricted-data profiling only in the user's authorized local environment.
- Do not send restricted raw data to external LLM APIs by default.
- Keep local profiling behind an explicit root: the workspace or a data root the user registered
  at server start. MCP tools never accept absolute paths.
- Never accept, echo, log, or store API keys through MCP tools or chat. Keys come from environment
  variables or `kodfc auth set`, and must not appear in errors, manifests, or reports.
- Publishing is two-step (`prepare_publication`, then `publish_dataset` with explicit
  confirmation) and defaults to a private repository.
- Keep label values redacted in public profile reports unless a user explicitly opts in locally.

## Catalog and Fitness Card rules

- Validate catalog changes with `kodfc catalog validate`.
- Validate card changes with `kodfc card validate`.
- Validate cross-file references with `kodfc repository status --repository-root .`.
- Validate profile documents against `profile-report` and preserve input fingerprint, limits,
  deterministic sampling parameters, and reproduction commands.
- Record review scope and evidence; do not assign a single overall quality score or ranking.
- Use `not_assessed` or `unknown` when evidence is insufficient.
- When changing a schema, update fixtures, tests, documentation, and compatibility notes together.
