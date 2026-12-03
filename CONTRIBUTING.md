# Contributing to CodeWiki

Thanks for your interest in contributing to CodeWiki — a Python-based repository analysis and documentation-generation system that clones a repository, builds a language-independent dependency graph, clusters components into a module hierarchy, and drives LLM agents to write hierarchical Markdown documentation. CodeWiki is part of the [Flamingo](https://flamingo.run) / [OpenFrame](https://openframe.ai) ecosystem.

According to the organization's repository graph, CodeWiki currently publishes no artifact consumed by another indexed repository, and no repository is recorded as depending on it (coverage is partial, so this does not rule out an unindexed consumer). Treat it as a standalone Python project when planning a change.

## Community, Not GitHub Issues

This repository does not use GitHub Issues or GitHub Discussions. Coordination, proposals, and questions go through the OpenMSP Slack community:

- [OpenMSP](https://www.openmsp.ai/)
- [Join the Slack workspace](https://join.slack.com/t/openmsp/shared_invite/zt-36bl7mx0h-3~U2nFH6nqHqoTPXMaHEHA)

Pull requests on [flamingo-stack/CodeWiki](https://github.com/flamingo-stack/CodeWiki/pulls) remain the mechanism for submitting code changes. If a change is non-trivial or needs discussion before code is written, raise it in Slack first rather than opening an issue.

## Setting Up a Development Environment

Full setup instructions — required tools, Python version, environment variables, IDE configuration, and the three ways to run CodeWiki locally (CLI, web app, Docker Compose) — live in the development docs rather than being duplicated here:

- [Environment Setup](./docs/development/setup/environment.md) — Python 3.12 toolchain, `pip install -e ".[dev]"`, the three-role LLM environment variables (cluster/main/fallback), and IDE/editor configuration for Black, Ruff, and Mypy.
- [Local Development](./docs/development/setup/local-development.md) — cloning, installing, running the `codewiki` CLI and the web application, Docker Compose, hot-reload expectations, and debugging with `debugpy`.
- [Architecture Overview](./docs/development/architecture/README.md) — how the CLI, dependency analysis, clustering, agent orchestration, and web layers fit together, useful context before changing any one of them.

If you are completely new to the project, start with the [Introduction](./docs/getting-started/introduction.md), [Prerequisites](./docs/getting-started/prerequisites.md), and [Quick Start](./docs/getting-started/quick-start.md) guides before diving into development setup.

## Development Workflow

### Branches

Several branch-name prefixes are reserved for automation and should not be used for manual work, since CI treats them specially:

- `code-documentation/` — used by the Flamingo Code Documentation pipeline for its own generated-documentation pull requests.
- `ai-fix/` and `setup/` — excluded from the code-graph job's pull-request trigger, as they are automation-owned.

For your own work, branch from `main` (the default branch) and use a short, descriptive, lowercase, hyphenated name that identifies the area of the codebase and the nature of the change — for example a `fix/` or `feature/` prefix followed by a brief slug.

### Pull Requests

1. Branch from `main`.
2. Make focused changes. A pull request that touches one concern — one analyzer, one CLI command, one agent tool — reviews faster and is easier to reason about against the rule catalog below.
3. Run the local checks described under "Code Style and Conventions" before pushing.
4. Open the pull request against [flamingo-stack/CodeWiki](https://github.com/flamingo-stack/CodeWiki/pulls). Pushing to `main` (on paths other than `docs/**` and `**.md`) re-indexes the code graph that the automated reviewer and documentation pipeline both read; a pull request additionally lets the Code Documentation workflow refresh overlay graphs for multi-repository change sets.
5. Request a review on demand: this repository's review is not automatic on every push. It runs on a new top-level pull request comment beginning with `@flamingo-review` (or `@flamingo-review full` to re-read the whole cumulative diff), on the `flamingo-review` label, or via the checkbox in the bot's own summary comment. A draft pull request gets its review invitation once it is marked ready.
6. Address findings, push updates, and request another pass the same way — review does not automatically re-run on every `synchronize` push unless the `flamingo-review-always` label is applied.
7. Once review passes and the change is approved, it is merged by a maintainer.

Do not open a GitHub Issue or Discussion to propose a change — this repository does not use them. Raise the proposal in the OpenMSP Slack community first if it needs discussion before code is written.

### Commit Messages

Write commit messages in the imperative mood, focused on one logical change per commit:

```text
Add FQDN double-colon validation to component ID normalizer

Reject identifiers using a single dot as the module/class separator
in dependency_analyzer/upstream_components.py, matching the ::
convention used elsewhere in the clustering pipeline.
```

- Keep the first line short (roughly 50–72 characters) and specific about *what* changed.
- Use the body to explain *why*, not a restatement of the diff — especially when the change affects shared conventions like the `Config` factory pattern, the `::` FQDN separator, or the three-role LLM configuration.
- Reference the affected module or pipeline stage by name (for example, "dependency analyzer", "agent orchestrator", "CLI config") so the history reads clearly without an issue tracker, since this repository has none.
- Avoid bundling unrelated changes (for example, a formatting pass and a behavior change) into one commit; split them so a reviewer — human or automated — can evaluate each independently.

## Code Style and Conventions

CodeWiki targets Python 3.12 (`pyproject.toml`, `requires-python = ">=3.12"`). The project's own tooling configuration sets the baseline:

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

That extra installs `pytest`, `pytest-cov`, `pytest-asyncio`, `black`, `mypy`, and `ruff`. Run them against the package before opening a pull request:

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
- **Dataclasses implement `to_dict`/`from_dict` explicitly.** Any `@dataclass` persisted or transferred across boundaries (CLI config, backend `Config`, agent instructions) implements `to_dict()` listing fields explicitly (not `dataclasses.asdict()`) and omitting empty optionals, plus a `from_dict(cls, data: dict)` classmethod doing explicit type coercion with named helpers and defaults.
- **API keys never serialized.** `cluster_api_key`, `main_api_key`, and `fallback_api_key` are runtime-only: fetched from the system keyring, and must never appear in `to_dict()` output or be written to `config.json`.
- **LLM configuration keeps the three-role pattern.** Anything that configures or consumes LLM settings defines all three roles — cluster, main, fallback — each with model name, API key, base URL, API version, max tokens, temperature, `temperature_supported`, and `max_token_field`. Collapsing roles or adding a new one without mirroring it in both the CLI config model and the backend `Config` dataclass is a breaking change.
- **`validate()` on configuration dataclasses.** Dataclasses under `codewiki/cli/` holding user-supplied configuration (URLs, model names, API keys) implement a `validate()` method delegating to the shared validators in `codewiki.cli.utils.validation` (`validate_url`, `validate_api_key`, `validate_model_name`) rather than ad-hoc checks inline in `from_dict` or command handlers.
- **Standalone scripts fix up `sys.path` first.** Scripts outside the installed package — root-level `test_*.py`, anything under `examples/` or `test-*/` — that import `codewiki.*` must call `sys.path.insert(0, ...)` with a path derived from `__file__` before any `codewiki` import.
- **Integration test scripts use the `TestResults` pattern.** Standalone scripts matching `test_*.py` at the repository root use a `TestResults` class with `add_test(name, passed, details)` and `print_summary()`, call `add_test` for every assertion path, and exit non-zero on failure — not `assert` or `pytest`.

These rules come from the active catalog the automated reviewer applies to this repository. Violating an `error`-severity rule is a likely blocker in review; `warn`-severity ones are flagged but not necessarily blocking.

## Running and Writing Tests

Test discovery, layout, and conventions are covered in full in [Testing](./docs/development/testing/README.md). In short:

- `pytest` is configured via `[tool.pytest.ini_options]` in `pyproject.toml` (`testpaths = ["tests"]`, pattern `test_*.py`). Several `test_*.py` scripts also live at the repository root and follow a non-`pytest` **`TestResults` accumulator** idiom (`add_test`, `print_summary`), while a few (`test_fqdn_normalization.py`, `test_component_name_forms.py`) use plain `assert` under `pytest`. Check the top of an existing file before adding to it, and follow its existing idiom rather than mixing the two.
- Run the pytest-style files directly against their path, since `testpaths` points at a `tests` directory not present in the indexed source tree:

```bash
pytest test_fqdn_normalization.py -v
```

- Run the `TestResults`-based integration scripts with the interpreter directly:

```bash
python3 test_clustering_integration.py
```

- New root-level test scripts must add the repository root to `sys.path` (derived from `__file__`) before importing `codewiki.*`, and any test constructing component identifiers must use the `<dotted.module.path>::<ComponentName>` format — see [Testing](./docs/development/testing/README.md) for the exact rules (CODEWIKI-009, CODEWIKI-009-2, CODEWIKI-010, CODEWIKI-005-2) and worked examples.
- Coverage reporting (`--cov=codewiki --cov-report=term-missing`) is wired into the default `pytest` invocation via `addopts`; there is no numeric coverage threshold enforced.

## Reporting Security Issues

Do not open a GitHub issue, pull request, or Slack post for a security vulnerability. Follow the process in [SECURITY.md](./SECURITY.md), which covers scope, what to include in a report, and what to expect from a response. For security-relevant coding patterns specific to this codebase — safe file access, outbound hub authentication, LLM output validation, and secret handling — see [Security](./docs/development/security/README.md).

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
- [ ] Any new root-level integration test script follows the `TestResults` accumulator pattern (`add_test`, `print_summary`) rather than `assert`/`pytest`, consistent with existing scripts such as `test_clustering_integration.py` and `test_fqdn_normalization.py`.
- [ ] `black`, `ruff`, and `mypy` run clean against `codewiki` with the project's configured settings.

### Documentation and Review Hygiene

- [ ] The pull request description explains *why* the change is needed, since there is no linked GitHub Issue to provide that context.
- [ ] If the change affects a documented module (see [Architecture Overview](./docs/development/architecture/README.md)), note that the reference documentation may need regeneration on merge — it is rebuilt automatically from the manifests and sources, not hand-edited.
- [ ] A review pass has been requested explicitly (via `@flamingo-review` comment, label, or the bot's summary checkbox) rather than assumed to run automatically.

## Where to Find More Documentation

- [Documentation Index](./docs/README.md) — the hub for all generated documentation, including getting-started guides, development docs, and the architecture reference.
- [Development Overview](./docs/development/README.md) — hub for environment setup, local development, architecture, testing, security, and contributing docs.
- [Architecture Overview](./docs/development/architecture/README.md) — how the CLI, dependency analysis, clustering, agent orchestration, and web layers fit together.

---
<div align="center">
  Built with 💛 by the <a href="https://www.flamingo.run/about"><b>Flamingo</b></a> team
</div>
