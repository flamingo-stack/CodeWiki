at# Local Development

CodeWiki is a Python package (requires Python `>=3.12`) that turns a repository into AI-generated Markdown documentation. It ships two ways to run it locally: the `codewiki` CLI (installed via `pyproject.toml`) and a web application (`codewiki/run_web_app.py`), plus a Dockerized version of the web app. This guide covers cloning, installing, running each mode, iterating on changes, and attaching a debugger.

> This repository has no recorded upstream dependencies or downstream consumers in the organization's code graph (coverage: partial). Treat it as a standalone tool you run against the repository you want documented, not as a service other repositories call into.

## Prerequisites

- Python 3.12 or later (set by `requires-python` in `pyproject.toml`).
- `pip` for installing dependencies from `requirements.txt` or the `pyproject.toml` project metadata.
- Git (the CLI shells out to Git through `GitPython` for repository validation, branch creation, and commits — see `codewiki/cli/git_manager.py`).
- Node.js `>=14.0.0` — `pyproject.toml` lists this under `[external]` because `mermaid-py` uses Node.js to validate Mermaid diagrams embedded in generated documentation.
- A system keyring backend (macOS Keychain, Windows Credential Manager, or a Linux Secret Service such as GNOME Keyring or KWallet) for storing LLM API keys — see `codewiki/cli/config_manager.py`.
- Docker and Docker Compose, only if you plan to run the web app in a container via `docker/docker-compose.yml`.

For broader environment variable and provider-configuration details, see [Environment Configuration](./environment.md).

## Clone And Setup

Clone the fork at `flamingo-stack/CodeWiki`:

```bash
git clone https://github.com/flamingo-stack/CodeWiki.git
cd CodeWiki
```

### Install With `pip` (editable install)

The project declares a console-script entry point (`codewiki = "codewiki.cli.main:cli"` in `pyproject.toml`), so an editable install gives you a live `codewiki` command backed by your checked-out source:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

To also install the development extras declared under `[project.optional-dependencies] dev` (`pytest`, `pytest-cov`, `pytest-asyncio`, `black`, `mypy`, `ruff`):

```bash
pip install -e ".[dev]"
```

### Install From `requirements.txt`

If you prefer a pinned dependency set (used by the Docker image) instead of the `pyproject.toml` ranges, install from `requirements.txt` directly:

```bash
pip install -r requirements.txt
```

This installs the full pinned stack the repository ships with, including `pydantic-ai`, `litellm`, `tree-sitter` and its per-language grammars, `GitPython`, `keyring`, `mermaid-parser-py`, `mermaid-py`, and `debugpy` (useful later for remote debugging).

### Verify The Install

```bash
codewiki version
```

This runs the `version` command defined in `codewiki/cli/main.py` and prints the CLI version along with a short description.

## Configure Credentials

CodeWiki's CLI needs LLM provider credentials before it can generate documentation. Configuration is split between a JSON file (`~/.codewiki/config.json`) for non-sensitive settings and the system keyring for API keys, managed by `ConfigManager` in `codewiki/cli/config_manager.py`.

Set credentials for the three provider roles — cluster, main, and fallback — using `codewiki config set`, implemented in `codewiki/cli/commands/config.py`:

```bash
codewiki config set \
  --cluster-api-key <key> --main-api-key <key> --fallback-api-key <key> \
  --cluster-base-url <url> --main-base-url <url> --fallback-base-url <url> \
  --cluster-model <model> --main-model <model> --fallback-model <model>
```

Older single-provider options (`--base-url`, `--api-path`, `--api-version`, `--max-token-field`, `--max-tokens`) are deliberately rejected with a migration message — use the per-provider `--cluster-*`, `--main-*`, and `--fallback-*` flags instead.

API keys are written to your OS keyring, never to `config.json`. If `config_manager.keyring_available` is `False` on your machine, `codewiki config set` will raise a `ConfigurationError` asking you to fix your system keychain setup.

## Running Locally

### Option 1: The `codewiki` CLI

Run the CLI from inside the repository you want documented (the CLI documents the repository it runs in — the `--additional-paths` option was removed and now raises a `click.UsageError` directing you to the hub's code-graph tools instead):

```bash
cd /path/to/target/repo
codewiki generate
```

By default this writes Markdown into `./docs`. Useful flags exposed by `codewiki/cli/commands/generate.py`:

```bash
# Verbose progress and debug logging
codewiki generate --verbose

# Force full regeneration, ignoring cached module trees
codewiki generate --no-cache

# Limit analysis to certain file patterns and exclude tests
codewiki generate --include "*.cs,*.py" --exclude "*Tests*,*Specs*"

# Focus generation on specific modules, choose a doc-type emphasis
codewiki generate --focus "src/core,src/api" --doc-type architecture

# Create a documentation branch and generate a static GitHub Pages viewer
codewiki generate --create-branch --github-pages

# Write Mermaid diagrams to a separate directory
codewiki generate --diagrams-output ./diagrams
```

`generate` performs pre-flight checks before touching the repository: it loads and validates configuration, validates the repository and detects its languages (`validate_repository` in `codewiki/cli/utils/repo_validator.py`), checks that the output directory is writable, and — if `--create-branch` is passed — requires a clean Git working tree (`GitManager.check_clean_working_directory` in `codewiki/cli/git_manager.py`) before creating a timestamped `docs/codewiki-<timestamp>` branch.

### Option 2: The Web Application

The web app (`codewiki/src/fe`) exposes an HTTP interface for submitting repositories, tracking background jobs, and viewing cached documentation. Start it directly with the bundled entry point:

```bash
python codewiki/run_web_app.py --host 0.0.0.0 --port 8000
```

This is the same command the Docker image runs by default (see `docker/Dockerfile`'s `CMD`). Once running, the app listens on port 8000 and exposes a health-checkable root route (`curl -f http://localhost:8000/` is how the Docker healthcheck probes it).

### Option 3: Docker Compose

`docker/docker-compose.yml` builds the image from `docker/Dockerfile` (context is the repository root) and runs the `codewiki` service:

```bash
cd docker
docker compose up --build
```

Key details from `docker/docker-compose.yml`:

- The container listens on `8000`, published to the host via `${APP_PORT:-8000}` — set `APP_PORT` in your shell or `.env` to remap the host port.
- Environment variables are loaded from a `.env` file one directory above `docker/` (`env_file: ../.env`); see [Environment Configuration](./environment.md) for what to put there.
- `../output` is mounted into `/app/output` so generated cache, docs, and dependency-graph artifacts survive container restarts.
- `~/.ssh` is mounted read-only into the container, which matters if the web app needs to clone private repositories over SSH.
- The service expects an external Docker network named `codewiki-network`; create it first if it does not already exist:

```bash
docker network create codewiki-network
docker compose -f docker/docker-compose.yml up --build
```

The Dockerfile installs Python 3.12-slim plus `git`, `curl`, `nodejs`, and `npm` system packages, installs Python dependencies from `requirements.txt`, and pre-creates `output/cache`, `output/temp`, `output/docs`, and `output/dependency_graphs` inside the image.

## Hot Reload / Watch Mode

CodeWiki does not ship a framework-level autoreload flag for either entry point in the inlined material (no `--reload` option is defined on `codewiki/src/fe` or in `codewiki/run_web_app.py`'s invocation). In practice, iterate locally as follows:

- **CLI changes**: because `pip install -e .` performs an editable install, edits to any file under `codewiki/` take effect the next time you invoke `codewiki <command>` — no reinstall needed.
- **Web app changes**: restart `python codewiki/run_web_app.py --host 0.0.0.0 --port 8000` after editing `codewiki/src/fe/*.py` (routes, templates, background worker, cache manager) to pick up changes, since the process loads these modules at startup.
- **Docker Compose**: `docker compose up --build` rebuilds the image, so re-run it after dependency changes (`requirements.txt`, `pyproject.toml`). For quick source-only edits, consider mounting the source tree as an additional volume in a local override of `docker/docker-compose.yml` rather than rebuilding, since the shipped compose file only mounts `../output` and `~/.ssh` by default.
- **Caching**: the documentation pipeline itself caches intermediate artifacts (for example `first_module_tree.json` under the output directory). When testing generation-logic changes, pass `--no-cache` to `codewiki generate` so stale cached module trees do not mask your edits.

## Debug Configuration

### Verbose CLI Output

The fastest way to see what the CLI is doing is `--verbose` on `codewiki generate`. This enables `logger.debug(...)` lines throughout `codewiki/cli/commands/generate.py` and `codewiki/cli/adapters/doc_generator.py`, including:

- Which configuration fields were loaded and whether keyring API keys were found (printed as ✓/✗ per provider).
- Detected languages and per-language file counts from repository validation.
- Per-stage progress from `ProgressTracker` (`codewiki/cli/utils/progress.py`), covering Dependency Analysis, Module Clustering, Documentation Generation, optional HTML Generation, and Finalization.
- Dependency-graph statistics (component count, leaf-node count, component-type breakdown) emitted by `CLIDocumentationGenerator._run_backend_generation` in `codewiki/cli/adapters/doc_generator.py`.

`CLIDocumentationGenerator._configure_backend_logging()` reconfigures the `codewiki.src.be` logger based on the same `--verbose` flag: verbose mode attaches a colored `StreamHandler` at `INFO` to stdout, while non-verbose mode caps the backend logger at `WARNING` on stderr. Both modes disable propagation to the root logger to avoid duplicate lines.

### Backend Entry Point Logging

When running the backend directly (`codewiki/src/be/main.py`), logging is initialized once via `setup_logging(level=logging.INFO)` from `codewiki.src.be.dependency_analyzer.utils.logging_config`, immediately followed by explicit `WARNING`-level caps on the `httpx`, `openai`, `openai._base_client`, and `anthropic` loggers — this suppresses noisy third-party SDK chatter while keeping your own `INFO`/`DEBUG` lines visible. The CLI's `create_logger()` in `codewiki/cli/utils/logging.py` applies the same third-party suppression (via `quiet_third_party_loggers()`) before returning a `CLILogger`.

A minimal way to exercise the backend module directly for debugging, mirroring `codewiki/src/be/main.py`'s `parse_arguments()`:

```bash
python -m codewiki.src.be.main --repo-path /path/to/target/repo
```

### Attaching A Python Debugger

`requirements.txt` includes `debugpy==1.8.15`, which supports attaching VS Code or another DAP-compatible debugger to a running Python process. A typical pattern is to wrap an entry point with `debugpy.listen(...)` and `debugpy.wait_for_client()` before the real work starts, then attach your editor's debugger to the chosen port. This applies equally to:

- `codewiki/cli/main.py`'s `main()` function (the CLI entry point), for stepping through `generate` or `config` command handling.
- `codewiki/run_web_app.py`, for stepping through request handling in `codewiki/src/fe/routes.py` or job execution in `codewiki/src/fe/background_worker.py`.
- `codewiki/src/be/main.py`'s `main()` coroutine, for stepping through `DocumentationGenerator.run()` without CLI argument parsing in the way.

Because `AgentOrchestrator.process_module` (in `codewiki/src/be/agent_orchestrator.py`) retries only a narrow set of transient provider failures — connection failure, rate limiting, request timeout, model server failure, and model unavailability — most other exceptions (including tool and filesystem errors) propagate immediately. This makes them good breakpoint targets: set a breakpoint in the exception-handling path of `process_module` rather than stepping through the full retry/backoff schedule.

### Useful Things To Inspect While Debugging

- `module_tree.json` and `first_module_tree.json` in the output directory (`config.docs_dir`) — the shared module tree that `AgentOrchestrator` reads, grafts into, and persists under an `asyncio.Lock` returned by `_tree_lock()`.
- `metadata.json` in the output directory — generation metadata (model names, timestamp, commit id, component/statistics counts) that `HTMLGenerator` (`codewiki/cli/html_generator.py`) reads when building the static viewer's info panel.
- The `DocumentationJob` object returned by `CLIDocumentationGenerator.generate()` — inspect `job.statistics.total_files_analyzed`, `job.statistics.leaf_nodes`, and `job.status` to see where a run stopped.
- Backend logger output under the name `codewiki.src.be` — this is the single logger CLI logging configuration targets, so breakpoints or log statements anywhere under `codewiki/src/be` surface there.

## Running Tests

Test discovery is configured in `pyproject.toml` under `[tool.pytest.ini_options]` (`testpaths = ["tests"]`, file pattern `test_*.py`). The repository root also contains a number of standalone `test_clustering_*.py` and `test_*.py` scripts (for example `test_clustering_debug.py`, `test_fqdn_normalization.py`, `test_local_config.py`) that exercise clustering and FQDN-normalization behavior directly; run them with:

```bash
python test_clustering_debug.py
```

or, if you installed the `dev` extras, with `pytest` against the configured `testpaths`. See [Testing](../testing/README.md) for conventions beyond local smoke-testing.

## Code Style And Review Rules

Before committing, note the active rules enforced on this repository (`codewiki/**/*.py`), several of which affect how you should structure new or edited code during local development:

- Every module under `codewiki/` should open with a multi-line module docstring describing its purpose and its place in the pipeline.
- `Config` (the backend dataclass in `codewiki/src/config.py`) must only be constructed through its `from_args` / `from_cli` classmethod factories — never `Config(...)` directly at a call site.
- LLM configuration must always define all three roles (cluster, main, fallback) with per-role model, API key, base URL, API version, max tokens, temperature, `temperature_supported`, and `max_token_field` — don't collapse them into a single provider when adding configuration.
- API key fields (`cluster_api_key`, `main_api_key`, `fallback_api_key`) must never be serialized by `to_dict()` or written to `config.json`; keep them keyring-only.
- Modules under `codewiki/src/` should log via `logging.getLogger(__name__)`, not `print()` — `print()` is reserved for CLI user-facing output under `codewiki/cli/`.
- `setup_logging()` must be called exactly once, in the entry-point module, immediately followed by `WARNING`-level suppression of `httpx`, `openai`, `openai._base_client`, and `anthropic`.

Formatting and linting tools are configured in `pyproject.toml`: `black` (line length 100, target `py312`), `ruff` (line length 100, target `py312`), and `mypy` (`python_version = "3.12"`, `warn_return_any = true`). Run them before committing if you installed the `dev` extras.

For repository structure and how these pieces fit together architecturally, see the [Architecture Overview](../architecture/README.md). For environment variables referenced by `docker/docker-compose.yml` and provider configuration, see [Environment Configuration](./environment.md).
