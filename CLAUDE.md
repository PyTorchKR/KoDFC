# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

`AGENTS.md` (imported above) is the authoritative rule set for scope, language, dataset/security
rules, and catalog/card rules. Read it before changing anything. This file adds commands and
architecture that are not written down there.

## Commands

Python 3.12+ managed with `uv`. The project root is the directory containing `pyproject.toml`.

```bash
uv sync --all-groups                      # install dev dependencies
uv run ruff check .                       # lint
uv run ruff format --check .              # format check (drop --check to apply)
uv run mypy                               # strict type check of src/kodfc
uv run pytest                             # full suite (~30-40s)
uv run pytest tests/test_catalog.py -k search   # single file / single test
uv lock --check                           # CI fails if uv.lock drifts from pyproject.toml
```

All four of ruff check, ruff format, mypy, and pytest must pass before handing off a change.
CI additionally enforces `--cov=kodfc --cov-branch --cov-fail-under=80` on Linux/macOS ×
Python 3.12/3.13.

Repository-data checks against the real `catalog/`, `cards/`, `acceptance/`, and `evidence/`
trees. CI runs the `repository` and `evidence` commands; the per-file `validate` commands are
for local use:

```bash
uv run kodfc catalog validate catalog/datasets.jsonl
uv run kodfc card validate cards/<source>/<dataset-id>.yaml
uv run kodfc repository status --repository-root .    # cross-file integrity
uv run kodfc repository audit --repository-root .     # acceptance counts
uv run kodfc evidence status --repository-root .
uv run kodfc evidence remote-ci --repository-root .
```

PyTorch example tests in `tests/pytorch/` are skipped unless torch is installed:

```bash
uv sync --all-groups --extra pytorch
uv run --extra pytorch pytest tests/pytorch
```

Release artifact checks (see `docs/release-checklist.md`):

```bash
uv build --no-build-isolation --offline
uv run --frozen python scripts/release_artifacts.py checksums write --dist-dir dist
uv run --frozen python scripts/release_artifacts.py checksums verify --dist-dir dist
uv run --frozen python scripts/release_artifacts.py wheel inspect --dist-dir dist
uv run --frozen python scripts/release_artifacts.py sdist inspect --dist-dir dist
```

Validation-path performance changes are measured before and after with
`uv run python benchmarks/benchmark_validation.py`.

## Architecture

KODFC is a validator and read-only query layer over data files that live in this same repository,
plus an opt-in agent workbench. The validators, the catalog service, and the read-only catalog MCP
tools never fetch from the network and never write into the repository trees they validate. Only
the workbench reaches the network, through `http.HttpClient` and behind the `network` capability,
and it writes only inside its workspace. The test suite makes no live calls:
`tests/conftest.py` replaces the default opener with one that fails the test.

### Data files vs. code

- `schemas/*.schema.json` are the source of truth for every document type. They sit at the repo
  root and are force-included into the wheel as `kodfc/schemas`. `schema_store.py` reads the
  packaged copy first and falls back to the source tree. A new schema must be registered in
  `SCHEMA_VERSIONS` there (one file per version; `SCHEMA_FILES` is derived as the latest
  file per name). Published version files are frozen; see `docs/schema-versioning.md`.
  `kodfc schema show` and the MCP `get_schema` tool take their choices
  from that mapping.
- `catalog/datasets.jsonl` plus `sources.yaml` and `taxonomy.yaml`, `cards/<source>/*.yaml`,
  `acceptance/records.jsonl`, and `evidence/program/*` are the validated data. Several of these
  are fixed paths hard-coded as `*_PATH` constants in the validators.
- Tests that read the real repository (`tests/test_golden_repository.py`, the audit and readiness
  tests) assert invariants, not current counts, so adding a catalog entry or recording the first
  acceptance does not break them. Keep it that way: never pin real-repository counts in a test.

### Entry points

- `kodfc` runs `cli.main`. `cli.py` is one argparse tree built in `_build_parser`, with one
  `_handler(args) -> int` per subcommand. Handlers import their implementation modules inside
  the function body so CLI startup stays light. `KODFCError` is the only exception turned into
  a user message, and it exits with code 2.
- `cli_parser.KoreanArgumentParser` rewrites argparse usage errors into Korean and deliberately
  never echoes the user's input or absolute paths. New custom parser errors must be added to its
  allowlists or they collapse into a generic message.
- `kodfc-mcp` runs `mcp_server.main`. `create_mcp_server(config, workbench)` registers two
  independent tool sets: the six read-only catalog tools (`_register_catalog`, needs
  `--repository-root`, `--inventory-index`, or `KODFC_REPOSITORY_ROOT`) and the thirteen workbench
  tools (`mcp_workbench.register_workbench_tools`, needs `--workspace`). At least one must be
  configured. The catalog tool set stays read-only and must not gain evidence or write
  capabilities; side effects belong to the workbench tools.
- `kodfc/__init__.py` exposes the public API lazily through `__getattr__`. A new public name
  needs three edits there: the `TYPE_CHECKING` import, `__all__`, and `_LAZY_EXPORTS`.
  `tests/test_public_api_surface.py` pins `__all__` as a versioned snapshot and checks that every
  export resolves.

### Workbench (adopted 2026-11-24, see `docs/redesign-2026-11.md`)

`workbench.Workbench` is the single service behind the workbench MCP tools. It composes:

- `secrets.SecretStore`: provider keys from env vars, then `~/.config/kodfc/secrets.toml`
  (0600). Key values must never reach MCP responses, errors, manifests, or logs. `kodfc auth`
  reads keys from a prompt or stdin, never argv.
- `http.HttpClient`: stdlib-only GET client restricted to HTTPS and an allowlist of hosts,
  with manual redirects (auth headers dropped across hosts) and size limits. Tests inject a fake
  `opener` (`tests/provider_fakes.py`); there are no live calls in the suite.
- `providers/`: one module per provider implementing `providers.base.Provider`
  (`search`, `get`, `list_files`, `download`), registered in `providers/__init__.py`. They pass
  license and access statements through and never infer them. `docs/providers.md` lists the
  endpoints and what still needs live verification.
- `workspace.Workspace`: tools address data only as `downloads/<provider>/<id>/...` or
  `@<root>/...`; `resolve()` walks each component and rejects symlinks. Data roots are fixed at
  server start (`--data-root name=path[:preview]`). Raw values (column names, label values,
  previews) are shown only when `ResolvedLocation.preview_allowed` is true.
- `analysis`: wraps `profilers.local.profile_path` and stores the full report under
  `<workspace>/reports/<report_id>.json`.
- `fit`: `assess_fit(problem_spec, dataset, profile)` returns per-requirement
  `met`/`not_met`/`unknown` with evidence. No overall score. `classify_license` reads terms only
  from well-known license identifiers.
- `publish`: `prepare_publication` writes a plan (file hashes, PII-shape scan counts, card draft,
  blocking items); `publish` uploads only an unblocked, unchanged plan with `confirm=True`.
  `huggingface_hub` is the optional extra `hf`.

- `jobs.JobManager`: `download_dataset`, `profile_data`, `prepare_publication`, and
  `publish_dataset` run as in-process jobs (threads, at most two running) and return
  `{job_id, state, result, error}`; `get_job` long-polls and `cancel_job` sets the job's
  `http.Activity`, which `HttpClient` checks between chunks. The synchronous `Workbench` methods
  stay the unit under test; the `start_*` methods wrap them. Prechecks that the agent should see
  immediately (capability, confirm, token, plan state) run before a job is created.

The workbench is exposed through MCP only. Do not add CLI equivalents of the workbench tools:
a shell-capable agent could then grant itself the capabilities and skip the publish
confirmation. `kodfc auth` is the only workbench-related CLI command.

`mcp_server.main` opens the catalog backend once and passes it to both `create_mcp_server(...,
backend=...)` and the workbench. `kodfc mcp verify-index --inventory-index DIR` performs the
first full verification from a terminal so a host startup timeout cannot prevent the cache from
being primed. Workspace records (source manifests, reports, plans) go through
`workspace.write_private_json` (temp file, then replace). `tests/test_error_contract.py` fails
when a workbench module raises an error code without a `_NEXT_ACTIONS` entry.

`InventoryIndexConfig.verification` is `"always"` for library callers; the MCP entry points
default to `"cached"` (`--index-verification`), which remembers a successful full verification
in the user cache dir and skips the full hash and table scans while the file identity and
manifest are unchanged.

Capabilities (`network`, `download`, `publish`) come only from `--enable` and are checked in
`Workbench._require`, not in tool descriptions. `skills/kodfc/SKILL.md` documents the agent
procedure; update it when a tool contract changes.

### Validation layers

`validation.py` parses and validates catalog, card, profile-report, and PyTorch-run-report
documents. Each validator runs JSON Schema first and then semantic checks that the schema cannot
express: duplicate JSON/YAML keys, YAML aliases, document depth, non-finite numbers
(`json_safety.py`), public URL safety (`urls.py`), and repository-relative artifact
paths (`artifact_paths.py`). Cross-field invariants live in `profile_invariants.py` and
`pytorch_run_invariants.py` and are shared by the code that generates a report and the code
that imports one, so both boundaries enforce the same rules.

### Repository service

`repository.py` holds `RepositoryConfig` and `DatasetCatalogService`, the single read-only
service behind both the `kodfc repository *` commands and the MCP server. It opens files through
directory file descriptors with no-follow flags, enforces size and count limits, and re-checks
file identity after reading, which is how path escape and symlink swaps are blocked. Keep new
file access inside these helpers rather than using plain `Path.read_text` on repository content.

### Collection and profiling pipelines

- `collectors/` is an offline pipeline: adapters (`adapters.py`, plus the fixed-format
  `aihub.py` and `nia_aihub_catalog.py`) produce raw records, `normalize.py` maps them to catalog
  entries with deterministic IDs from `ids.py`, and `pipeline.py` applies schema and duplicate
  checks. `collector_workflow.py` owns the file I/O around it. Output status is always `draft`
  and access or usage conditions are never inferred.
- `profilers/local.py` is a deterministic read-only profiler confined to `--allowed-root`.
  `profile_output.py` renders JSON, YAML, or Markdown, hashes label values and column names by
  default, and refuses to overwrite existing output or write inside the analyzed directory.
- `card_template.py` and `catalog_links.py` generate a `metadata`-level card draft and link it
  into a new catalog file without clobbering the original.

### Acceptance and evidence stack

These modules live in `src/kodfc/program/` (import as `kodfc.program.<module>`), apart from
the user-facing catalog and workbench code. They are layered bottom-up:

1. `acceptance.py` defines the decision model. Each check is `passed`, `failed`, or
   `not_verifiable`, and automated reviewer identities are rejected.
2. `acceptance_records.py` reads the human-approval ledger, `artifact_audit.py` statically
   audits profile and PyTorch artifacts linked from cards, and `execution_evidence.py`
   cross-checks reproducibility and CPU-run evidence against local Git objects through
   `git_evidence.py`. `DatasetCatalogService.audit_repository()` composes these into
   `kodfc repository audit`, which reports structural validity separately from accepted counts.
3. `program_evidence.py`, `release_evidence.py`, `remote_ci.py`, and `analysis_candidates.py`
   validate the fixed ledgers under `evidence/program/`. A missing ledger file is a valid
   zero-record result, not an error. New ledger validators reuse `load_evidence_ledger` and the
   `check_*` helpers exported at the bottom of `program_evidence.py`.
4. `roadmap_readiness.py` re-runs all of the above and cross-checks IDs, commits, and
   fingerprints for the monthly gates. It exits 1 when a gate is not ready.

The real evidence ledgers do not exist yet, so `kodfc evidence readiness` currently reports
not ready by design. Evidence and acceptance records are human declarations reviewed in pull
requests. Never generate them to make a gate pass, and never promote a catalog or card status
without the matching acceptance record in the same change. Git ancestry checks need full
history, which is why CI checks out with `fetch-depth: 0`.

### Shared low-level modules

The evidence validators used to carry private copies of the same helpers. Reuse these instead
of adding another copy:

- `secure_io.py`: no-follow descriptor reads of fixed repository paths and `stat_identity`.
  Directories compare by device and inode only, because an unrelated new entry changes a
  directory's mtime and size.
- `json_safety.py`: finite-number JSON loading, `iter_jsonl_lines` (never `str.splitlines()`,
  which also splits on U+2028 inside valid JSON strings), duplicate-key and depth checks.
- `text_encoding.py`: picks UTF-8, CP949, or BOM-marked UTF-16 for user data files by strict
  decoding, never by guessing. Returns `None` when nothing decodes; callers must report that.
- `identities.py`: the single rule for automated versus human reviewer identities and for
  comparing two identities.
- `urls.py`: public URL safety. `collectors/urls.py` is only a shim that converts its error
  into the collectors' `NormalizationError`.
- `timestamps.py`: strict RFC 3339 parsing. Date-only fields are KST calendar dates, and an
  instant is converted to KST before it is compared with one.
- `roadmap_plan.py`: the support-period months, cumulative minimums, and final targets. The
  package version comes from `kodfc.__version__`; do not hard-code `0.1.0` in new code.

### Release tooling

`src/kodfc/release_artifacts.py` is intentionally standard-library only with no `kodfc` imports.
`scripts/release_artifacts.py` loads it by file path so it runs without the package installed.
Keep it that way when editing it.

### Tests

`tests/conftest.py` provides a `repository_root` fixture that builds a temporary KODFC repository
from `tests/fixtures/` plus the real `sources.yaml` and `taxonomy.yaml`. Use it for service, CLI,
and MCP tests instead of pointing at the real tree. Fixtures must be synthetic, and files used as
adapter fixtures carry `.synthetic.` in their name. `tests/test_pytorch_optional_dependency.py`
enforces that `torch` stays out of the core dependencies.

## Further reading

`docs/README.md` indexes every document by audience. `docs/project-overview.md` explains the
background and design, `docs/redesign-2026-11.md` is the adopted workbench design, `docs/roadmap.md`
holds the support-program gates and decisions, and `docs/current-work.md` is the work board.
`CONTRIBUTING.md` section 6 holds the documentation writing rules. `docs/schema-v0.1.md` covers field rules, `docs/acceptance-audit.md`,
`docs/program-evidence.md`, and `docs/roadmap-readiness.md` cover the evidence stack,
`docs/mcp-preview.md` covers the MCP boundary, and `docs/roadmap-status.md` holds current counts.
