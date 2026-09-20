# KODFC repository instructions

## Project scope

- KODFC documents and validates the fitness-for-use of Korean public AI datasets.
- Use Python 3.12 or newer and manage environments and dependencies with `uv`.
- Write user-facing documentation and CLI messages primarily in Korean.
- Keep code identifiers, schema fields, command names, and public Python APIs in English.
- Keep the in-period MCP work to the local stdio, read-only preview documented in
  `docs/mcp-preview.md`. Remote transports, recommendation, comparison, arbitrary-path
  profiling, LLM calls, and GPU jobs remain post-support-program milestones.
- `docs/mcp-workflow-roadmap.md` and `docs/problem-fitness-assessment.md` are unadopted
  proposals; the rules in this file stay in force until the change bundle described in
  section 13 of `docs/mcp-workflow-roadmap.md` lands.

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

## Dataset and security rules

- Never commit raw datasets, approved samples, personal information, API keys, or restricted derivatives.
- Prefer official provider pages and other primary sources for catalog and card claims.
- Do not infer unclear license, redistribution, commercial-use, or access conditions.
- Run restricted-data profiling only in the user's authorized local environment.
- Do not send restricted raw data to external LLM APIs by default.
- Keep local profiling behind an explicit `allowed_root`; do not add it to the MCP preview.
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
