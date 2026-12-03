# Contributing Guidelines

CodeWiki is a Python-based repository analysis and documentation-generation system: it clones a repository, builds a language-independent dependency graph, clusters components into a module hierarchy, and drives LLM agents to write hierarchical Markdown documentation. These guidelines describe how to propose a change to this repository in a way that keeps the codebase consistent and keeps the automated code review passing.

> This repository is not tracked through GitHub Issues or GitHub Discussions. Coordination, proposals and questions go through the OpenMSP Slack community (https://www.openmsp.ai/, invite: https://join.slack.com/t/openmsp/shared_invite/zt-36bl7mx0h-3~U2nFH6nqHqoTPXMaHEHA). Pull requests on `https://github.com/flamingo-stack/CodeWiki/pulls` remain the mechanism for submitting code changes.

## Before You Start

Read `../README.md` for the development documentation index and `../architecture/README.md` for how the pipeline's stages fit together. If you have not set up the project yet, `../setup/environment.md` and `../setup/local-development.md` cover the prerequisites and local workflow.

This repository has an automated reviewer (🦩 Flamingo Code Review) and a documentation pipeline (🦩 Flamingo Code Documentation) that both run from `.github/workflows/`. The review workflow enforces a catalog of repository-specific rules — summarized below — in addition to general code quality. Understanding them before you write code saves a review round-trip.

## Code Style and Conventions

CodeWiki targets Python 3.12 (see `pyproject.toml`, `requires-python = ">=3.12"`). The project's own tooling configuration sets the baseline:

| Tool | Configuration | Source |
|------|---------------|--------|
| Black | `line-length = 100`, `target-version = ['py312']` | `pyproject.toml` `[tool.black]` |
| Ruff | `line-length = 100`, `target-version = "py312"` | `pyproject.toml` `[tool.ruff]` |
| Mypy | `python_version = "3.12"`, `warn_return_any = true`, `warn_unused_configs = true` | `pyproject.toml` `[tool.mypy]` |
| Pytest | `testpaths = ["tests"]`, files `test_*.py`, classes `Test*`, functions `test_*` | `pyproject.toml` `[tool.pytest.ini_options]` |

Install the development extras before formatting or type-checking locally:

```bash
pip install -e ".[dev]"
```

That extra (`[project.optional-dependencies].dev` in `pyproject.toml`) installs `pytest`, `pytest-cov`, `pytest-asyncio`, `black`, `mypy`, and `ruff`. Run them against the package before opening a pull request:

```bash
black codewiki
ruff check codewiki
mypy codewiki
```

### Repository-Specific Conventions Enforced by Code Review

The automated reviewer applies a catalog of rules specific to this repository's structure. The ones most relevant to day-to-day contributions:

- **Module docstrings.** Every `.py` file under `codewiki/` must open with a triple-quoted module-level docstring describing what the module does and where it sits in the pipeline. A one-line docstring is not enough for a non-trivial module — enumerate its responsibilities.
- **Logging, not `print()`.** Code under `codewiki/src/` must log through a module-level `logger = logging.getLogger(__name__)`, never `print()`. `print()` is reserved for CLI user-facing output under `codewiki/cli/` and for standalone scripts. Centralized setup lives in `codewiki.src.be.dependency_analyzer.utils.logging_config.setup_logging`; new modules must not call `logging.basicConfig()` themselves. `setup_logging()` itself is called exactly once, in the entry-point module (`main.py`), immediately after the import — never from a library module or a CLI command handler.
- **Suppress noisy third-party loggers at the entry point.** Any module that calls `setup_logging()` must immediately follow it with explicit `setLevel(logging.WARNING)` calls for `httpx`, `openai`, `openai._base_client`, and `anthropic`, before any other imports or logic that could trigger them.
- **Component identifiers use `::`.** Fully-qualified component IDs in the dependency graph and clustering system follow `<dotted.module.path>::<ComponentName>` — the double colon is the canonical separator between the module path and the component/class name. Code that builds, parses, or validates these IDs must check for `::`, not a bare dot.
- **Sequential integer IDs for LLM clustering calls.** When component lists are sent to the LLM for clustering, represent them as sequential integers via `create_component_id_map`, and resolve the response back to FQDNs with `normalize_component_ids_by_lookup`. Quoted integer strings (`"0"`) are accepted via `int()` conversion; non-integer strings and out-of-range integers are rejected with a logged `❌` warning and excluded from the output.
- **`Config` via named factories only.** The backend `Config` dataclass (`codewiki/src/config.py`) must only be constructed through its classmethod factories (`from_args`, `from_cli`), never `Config(...)` directly at a call site. A new construction context needs a new named classmethod, not a scattered direct call.
- **Dataclasses implement `to_dict`/`from_dict` explicitly.** Any `@dataclass` persisted or transferred across boundaries (CLI config, backend `Config`, agent instructions) implements `to_dict()` listing fields explicitly (not `asdict()`) and omitting empty optionals, plus a `from_dict(cls, data: dict)` classmethod doing explicit type coercion with named helpers and defaults.
- **API keys never serialized.** `cluster_api_key`, `main_api_key`, and `fallback_api_key` are runtime-only: fetched from the system keyring, and must never appear in `to_dict()` output or be written to `config.json`.
- **LLM configuration keeps the three-role pattern.** Anything that configures or consumes LLM settings defines all three roles — cluster, main, fallback — each with model name, API key, base URL, API version, max tokens, temperature, `temperature_supported`, and `max_token_field`. Collapsing roles or adding a new one without mirroring it in both the CLI config model and the backend `Config` dataclass is a breaking change.
- **`validate()` on configuration dataclasses.** Dataclasses under `codewiki/cli/` holding user-supplied configuration (URLs, model names, API keys) implement a `validate()` method delegating to the shared validators in `codewiki.cli.utils.validation` (`validate_url`, `validate_api_key`, `validate_model_name`) rather than ad-hoc checks inline in `from_dict` or command handlers.
- **Standalone scripts fix up `sys.path` first.** Scripts outside the installed package — root-level `test_*.py`, anything under `examples/` or `test-*/` — that import `codewiki.*` must call `sys.path.insert(0, ...)` with a path derived from `__file__` before any `codewiki` import.
- **Integration test scripts use the `TestResults` pattern.** Standalone scripts matching `test_*.py` at the repository root use a `TestResults` class with `add_test(name, passed, details)` and `print_summary()`, call `add_test` for every assertion path, and exit non-zero on failure — not `assert` or `pytest`.

These are drawn from the active rule catalog the reviewer applies to this repository; violating one of the `error`-severity rules above is a likely blocker in review, and the `warn`-severity ones are flagged but not necessarily blocking.

## Branch Naming and PR Process

The documentation and review pipelines reserve several branch-name prefixes for automation; avoid starting a branch you create by hand with one of these, since they are treated specially by CI:

- `code-documentation/` — the prefix the Flamingo Code Documentation pipeline uses for its own generated-documentation pull requests (`DOCS_BRANCH_PREFIX` in `.github/workflows/code-documentation.yml`).
- `ai-fix/` and `setup/` — excluded from the code-graph job's pull-request trigger in the same workflow, as they are automation-owned branches.

For your own work, use a short, descriptive branch name that identifies the area of the codebase and the nature of the change, for example a prefix like `fix/` or `feature/` followed by a brief slug. Keep branch names lowercase and hyphenated.

### Pull Request Workflow

1. Branch from `main` (the default branch; it is also what `SOURCE_BRANCH` defaults to for the documentation pipeline).
2. Make focused changes. A pull request that touches one concern — one analyzer, one CLI command, one agent tool — reviews faster and is easier to reason about against the rule catalog above.
3. Run the local checks described under "Code Style and Conventions" before pushing.
4. Open the pull request against `flamingo-stack/CodeWiki`. Pushing to the default branch (on paths other than `docs/**` and `**.md`) re-indexes the code graph that the automated reviewer and documentation pipeline both read; a pull request additionally lets the Code Documentation workflow refresh overlay graphs for multi-repository change sets.
5. Request a review on-demand. This repository's code review is not automatic on every push: it runs on a new top-level pull request comment beginning with `@flamingo-review` (or `@flamingo-review full` to re-read the whole cumulative diff), on the `flamingo-review` label, or via the checkbox in the bot's own summary comment. A draft pull request gets its review invitation once it is marked ready.
6. Address findings, push updates, and request another pass the same way once you are ready — review does not automatically re-run on every `synchronize` push unless the `flamingo-review-always` label is applied.
7. Once review passes and the change is approved, it is merged by a maintainer.

> Do not open a GitHub Issue or Discussion to propose a change — this repository does not use them. Raise the proposal in the OpenMSP Slack community first if it needs discussion before code is written.

## Commit Message Format

Write commit messages that describe the change in the imperative mood, focused on one logical change per commit:

```text
Add FQDN double-colon validation to component ID normalizer

Reject identifiers using a single dot as the module/class separator
in dependency_analyzer/upstream_components.py, matching the ::
convention used elsewhere in the clustering pipeline.
```

Guidelines:

- Keep the first line short (roughly 50-72 characters) and specific about *what* changed.
- Use the body to explain *why*, not a restatement of the diff — especially when the change affects shared conventions like the `Config` factory pattern, the `::` FQDN separator, or the three-role LLM configuration.
- Reference the affected module or pipeline stage by name (for example, "dependency analyzer", "agent orchestrator", "CLI config") so the history reads clearly without needing an issue tracker, since this repository has none.
- Avoid bundling unrelated changes (for example, a formatting pass and a behavior change) into one commit; split them so a reviewer — human or automated — can evaluate each independently.

## Review Checklist

Before requesting review, verify your change against the following:

### Correctness and Structure

- [ ] The change is scoped to one concern and does not mix unrelated edits.
- [ ] New or modified `.py` files under `codewiki/` open with a module-level docstring describing the module's purpose and its role in the pipeline.
- [ ] Any new dependency-graph or clustering code uses `::` (not a bare dot) as the separator in fully-qualified component identifiers.
- [ ] Any new `Config` usage goes through `from_args` or `from_cli`, not a direct `Config(...)` call.
- [ ] Any new persisted/transferred dataclass implements explicit `to_dict()`/`from_dict()` rather than relying on `dataclasses.asdict()` or bare field defaults.
- [ ] No API key field (`cluster_api_key`, `main_api_key`, `fallback_api_key`, or an equivalent new secret) is written into a `to_dict()` output or persisted to `config.json`.
- [ ] Any new or changed LLM configuration preserves the cluster/main/fallback three-role structure in both the CLI config model and the backend `Config` dataclass.

### Logging and Diagnostics

- [ ] Backend code (`codewiki/src/**`) logs via `logging.getLogger(__name__)`, not `print()`.
- [ ] No module other than the entry point calls `setup_logging()` or `logging.basicConfig()`.
- [ ] If the change touches an entry-point module, the third-party logger suppression (`httpx`, `openai`, `openai._base_client`, `anthropic` at `WARNING`) is still in place immediately after `setup_logging()`.

### Scripts and Tests

- [ ] Any new standalone script outside the installed package (`test_*.py` at the repository root, `examples/`, `test-*/`) inserts the repository root into `sys.path` via `__file__` before importing `codewiki.*`.
- [ ] Any new root-level integration test script follows the `TestResults` accumulator pattern (`add_test`, `print_summary`) rather than `assert`/`pytest`, consistent with the existing scripts such as `test_clustering_integration.py` and `test_fqdn_normalization.py`.
- [ ] `black`, `ruff`, and `mypy` run clean against `codewiki` with the project's configured settings.

### Documentation and Review Hygiene

- [ ] The pull request description explains *why* the change is needed, since there is no linked GitHub Issue to provide that context.
- [ ] If the change affects a documented module (see `../architecture/README.md` and the module-level docs under `docs/reference/architecture/`), note that the reference documentation may need regeneration on merge — it is rebuilt automatically from the manifests and sources, not hand-edited.
- [ ] A review pass has been requested explicitly (via `@flamingo-review` comment, label, or the bot's summary checkbox) rather than assumed to run automatically.

For environment setup and the local development loop referenced throughout this checklist, see `../setup/environment.md` and `../setup/local-development.md`. For how the pipeline stages (dependency analysis, clustering, agent orchestration, documentation generation) relate to one another, see `../architecture/README.md`.
