chash# Development Environment Setup

This guide walks through setting up a local development environment for CodeWiki, the Python-based repository analysis and documentation-generation system. It covers the required tools, Python environment, environment variables, IDE configuration, and editor extensions needed to work on the codebase productively.

> CodeWiki currently has no recorded upstream dependencies or downstream consumers in the organization's repository graph (coverage: partial). Treat it as a standalone Python project when setting up your environment.

## Prerequisites Overview

Before following this guide, make sure you have read the [Prerequisites](../../getting-started/prerequisites.md) and [Introduction](../../getting-started/introduction.md) pages. This document assumes you already have a local clone of the repository:

```bash
git clone https://github.com/flamingo-stack/CodeWiki.git
cd CodeWiki
```

## Required Development Tools

CodeWiki is a Python package (`pyproject.toml`, `name = "codewiki"`) built with `setuptools`. The following tools are required to develop, test, and run it locally.

| Tool | Requirement | Why It's Needed |
| --- | --- | --- |
| Python | `>=3.12` (per `requires-python` in `pyproject.toml`) | CodeWiki's runtime, CLI, and web app all target Python 3.12. |
| pip | Bundled with Python 3.12 | Installs the package and its dependencies. |
| Node.js | `>=14.0.0` | Required at build time for `mermaid-py`, which validates Mermaid diagrams embedded in generated documentation (see the `[external]` section of `pyproject.toml`). |
| Git | Any recent version | Used by `GitPython` (a runtime dependency) for repository cloning, branch creation, and commits performed by the CLI's `GitManager`. |
| System keychain | macOS Keychain Access, Windows Credential Manager, or Linux Secret Service (GNOME Keyring / KWallet) | The CLI's `ConfigManager` stores API keys via the `keyring` package rather than in plaintext config files. |

### Installing CodeWiki Locally

Install the package in editable mode along with its development dependencies, which are declared under `[project.optional-dependencies].dev` in `pyproject.toml`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

The `dev` extra installs:

- `pytest` and `pytest-cov` — test running and coverage
- `pytest-asyncio` — async test support (the documentation pipeline uses `asyncio`)
- `black` — code formatting (configured for `line-length = 100`, `target-version = ['py312']`)
- `mypy` — static type checking (configured with `python_version = "3.12"`)
- `ruff` — linting (configured for `line-length = 100`, `target-version = "py312"`)

Alternatively, install runtime dependencies directly from the pinned list in `requirements.txt`, which includes the LLM client libraries (`openai`, `anthropic`, `litellm`, `pydantic-ai`), the Tree-sitter parser bindings used by the dependency analyzers, and the web framework (`fastapi`, `uvicorn`, `starlette`):

```bash
pip install -r requirements.txt
```

### Verifying The CLI Installation

`pyproject.toml` registers a console script entry point: `codewiki = "codewiki.cli.main:cli"`. After installation, confirm the CLI is on your `$PATH`:

```bash
codewiki version
```

This calls the `version` command defined in `codewiki/cli/main.py`, which prints the installed CodeWiki CLI version and a short description.

### Docker Compose (Optional)

A Docker Compose definition is available at `docker/docker-compose.yml` for running the stack without a local Python installation. See [Run CodeWiki With Docker Compose](../../getting-started/how-to/run-codewiki-with-docker-compose.md) for the full walkthrough.

## Environment Variables For Development

CodeWiki's backend `Config` object (`codewiki/src/config.py`) reads several environment variables at import time via `load_dotenv()`, and additional ones inside `Config.from_args`. A local `.env` file (loaded automatically by `python-dotenv`) is the recommended way to supply these during development.

### LLM Provider Configuration (Three-Role Pattern)

CodeWiki's configuration follows a three-role LLM pattern — **cluster**, **main**, and **fallback** — each with its own model, API key, and base URL. This structure is enforced throughout the codebase: the CLI's `Configuration` dataclass (`codewiki/cli/models/config.py`) and the backend `Config` dataclass (`codewiki/src/config.py`) both mirror it.

| Variable | Required | Purpose |
| --- | --- | --- |
| `MAIN_MODEL` | No (defaults to `claude-sonnet-4`) | Model used for the primary documentation-generation phase. |
| `CLUSTER_MODEL` | No (defaults to the value of `MAIN_MODEL`) | Model used for module clustering during dependency analysis. |
| `FALLBACK_MODEL` | **Yes** | Model used when the main generation path needs a fallback. `Config.from_args` raises a `ValueError` if unset. |
| `LLM_BASE_URL` | No (defaults to `http://0.0.0.0:4000/`) | Base URL applied to all three provider roles (cluster, main, fallback) when running via `from_args`. |
| `CLUSTER_API_KEY` | **Yes** | API key for the cluster-model provider. |
| `MAIN_API_KEY` | **Yes** | API key for the main/generation-model provider. |
| `FALLBACK_API_KEY` | **Yes** | API key for the fallback-model provider. |

`Config.from_args` validates that `CLUSTER_API_KEY`, `MAIN_API_KEY`, and `FALLBACK_API_KEY` are all present, and will raise a descriptive `ValueError` naming the missing variable if any one of them is absent.

A minimal `.env` for running the backend directly (`codewiki/src/be/main.py`) looks like:

```bash
MAIN_MODEL=claude-sonnet-4
CLUSTER_MODEL=claude-sonnet-4
FALLBACK_MODEL=glm-4p5
LLM_BASE_URL=http://0.0.0.0:4000/
CLUSTER_API_KEY=your-cluster-provider-key
MAIN_API_KEY=your-main-provider-key
FALLBACK_API_KEY=your-fallback-provider-key
```

> Never commit real API keys to version control. Refer to your environment configuration for the actual values used in your setup.

### Local Testing Variables

The `test_local_config.py` script at the repository root exercises the full configuration lifecycle (saving, loading, building a backend `Config`, and constructing LLM services) using a separate `.env.local` file rather than `.env`. It expects:

| Variable | Purpose |
| --- | --- |
| `OPENAI_API_KEY` | Used as both the cluster and main model API key in the test scenario. |
| `ANTHROPIC_API_KEY` | Used as the fallback model API key in the test scenario. |

Run it after creating `.env.local` at the repository root:

```bash
python test_local_config.py
```

### CLI-Persisted Configuration (Alternative To Environment Variables)

Instead of environment variables, CLI usage can persist configuration to `~/.codewiki/config.json` (non-secret settings) and the system keyring (API keys only — see `codewiki/cli/config_manager.py`). This is set via `codewiki config set`:

```bash
codewiki config set --cluster-api-key sk-abc123 \
    --main-api-key sk-abc123 \
    --fallback-api-key sk-def456 \
    --cluster-base-url https://api.anthropic.com/v1 \
    --main-base-url https://api.anthropic.com/v1 \
    --fallback-base-url https://api.anthropic.com/v1 \
    --cluster-model claude-sonnet-4 \
    --main-model claude-sonnet-4 \
    --fallback-model glm-4p5
```

> API keys are **never** written to `config.json`. They are stored exclusively in the system keychain (macOS Keychain Access, Windows Credential Manager, or Linux Secret Service) via the `keyring` package, and are fetched at runtime by `ConfigManager.get_cluster_api_key()`, `get_main_api_key()`, and `get_fallback_api_key()`.

See [Configure the CodeWiki CLI](../../getting-started/how-to/configure-the-codewiki-cli.md) for the complete option reference, and [Generate Documentation for a Repository Using the CodeWiki CLI](../../getting-started/how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md) for a full generation walkthrough.

### Web Application Variables

When running the web app locally, `WebAppConfig` (`codewiki/src/fe/config.py`) provides server and directory defaults. These are class attributes, not environment variables, but can be overridden at the application level before `WebAppConfig.ensure_directories()` runs:

| Setting | Default | Notes |
| --- | --- | --- |
| `DEFAULT_HOST` | `127.0.0.1` | Local loopback binding. |
| `DEFAULT_PORT` | `8000` | Default web app port. |
| `CACHE_DIR` | `./output/cache` | Cached generated-documentation storage. |
| `TEMP_DIR` | `./output/temp` | Temporary processing artifacts. |
| `OUTPUT_DIR` | `./output` | Root output directory. |

See [Run the CodeWiki Web App Locally](../../getting-started/how-to/run-the-codewiki-web-app-locally.md) for the full startup sequence, including `codewiki/run_web_app.py`.

## Local Configuration Flow

The diagram below shows how environment variables and CLI-persisted settings both resolve into the same runtime `Config` object used by the documentation pipeline, per `codewiki/src/config.py`.

```mermaid
flowchart TD
    EnvFile[".env Environment Variables"] --> FromArgs["Config.from_args"]
    CliArgs["CLI Arguments"] --> FromArgs
    WebJob["Web Job Request"] --> FromWebJob["Config.from_web_job"]
    FromWebJob --> FromArgs
    PersistedConfig["~ / .codewiki / config.json Plus Keyring"] --> FromConfigManager["Config.from_config_manager"]
    FromConfigManager --> FromCli["Config.from_cli"]
    FromArgs --> RuntimeConfig["Validated Config Object"]
    FromCli --> RuntimeConfig
    RuntimeConfig --> Pipeline["Dependency Analysis and Documentation Generation"]
```

> Only the named classmethod factories (`from_args`, `from_cli`, `from_web_job`, `from_config_manager`) construct `Config` instances in this codebase. Direct `Config(...)` instantiation at new call sites would depart from the established pattern.

## IDE Recommendations And Setup

Any editor with solid Python language-server support works for CodeWiki. The project's own tooling configuration (in `pyproject.toml`) assumes an editor that can run `black`, `ruff`, and `mypy`, so the recommendations below focus on wiring those up.

### Visual Studio Code

Visual Studio Code is a practical default because the formatting and linting tools declared in `pyproject.toml` have first-class extensions.

1. Open the cloned repository as the workspace root.
2. Select the `.venv` interpreter created during setup (Command Palette → "Python: Select Interpreter").
3. Configure the workspace to use `black` for formatting with the project's line length:

```json
{
  "python.formatting.provider": "none",
  "[python]": {
    "editor.defaultFormatter": "ms-python.black-formatter",
    "editor.formatOnSave": true
  },
  "black-formatter.args": ["--line-length", "100"]
}
```

4. Point `ruff` and `mypy` at the project configuration already defined in `pyproject.toml` (`[tool.ruff]` and `[tool.mypy]`); both tools read these settings automatically when run from the repository root.

### PyCharm

PyCharm's built-in Python support also works well:

1. Open the repository root as a project.
2. Configure the project interpreter to point at the `.venv` created with `python -m venv .venv`.
3. Set the project's code style line length to `100` to match `[tool.black]` and `[tool.ruff]` in `pyproject.toml`.
4. Enable the "Black" and "Ruff" plugins (via PyCharm's plugin marketplace) if you want in-editor formatting and linting matching the CI configuration.

### General Editor Configuration

Regardless of editor, keep these project conventions in mind, since they are enforced by the active code review rules for this repository:

- Every `.py` file under `codewiki/` should open with a module-level docstring describing its purpose and role in the pipeline — not a one-line summary.
- Backend modules (`codewiki/src/**/*.py`) must use `logging.getLogger(__name__)` rather than `print()` for diagnostic output; `print()` is reserved for CLI user-facing output under `codewiki/cli/`.
- `setup_logging()` from `codewiki.src.be.dependency_analyzer.utils.logging_config` is called exactly once, at the top-level entry point (`codewiki/src/be/main.py`) — individual modules must not call it again or call `logging.basicConfig()` themselves.

An editor that highlights missing docstrings and bare `print()` calls (most Python linters, including `ruff`, can be configured to do this) will help you stay consistent with these conventions as you edit.

## Editor Extensions And Plugins

The following extensions map directly to the tooling declared in `pyproject.toml`'s `[project.optional-dependencies].dev` section and are recommended for any editor that supports them:

| Tool | Purpose | Configuration Source |
| --- | --- | --- |
| Black formatter | Auto-formats Python code on save | `[tool.black]` in `pyproject.toml`: `line-length = 100`, `target-version = ['py312']` |
| Ruff | Fast linting | `[tool.ruff]` in `pyproject.toml`: `line-length = 100`, `target-version = "py312"` |
| Mypy | Static type checking | `[tool.mypy]` in `pyproject.toml`: `python_version = "3.12"`, `warn_return_any = true`, `warn_unused_configs = true` |
| Pytest runner | Run and debug tests from the editor | `[tool.pytest.ini_options]` in `pyproject.toml`: `testpaths = ["tests"]`, test files matched by `test_*.py` |
| Mermaid previewer | Preview the `.mmd` diagram files generated alongside documentation | N/A — useful when inspecting files like those under `docs/diagrams/architecture/` |
| Git integration | Review diffs and commits created by `GitManager` | N/A — any built-in or plugin-based Git client |

Because the dependency analyzers in `codewiki/src/be/dependency_analyzer/analyzers/` use Tree-sitter bindings for Python, JavaScript, TypeScript, Java, C, C++, C#, and PHP, an editor with syntax highlighting for all of these languages is useful when navigating or modifying analyzer code, even though CodeWiki itself is a pure-Python project.

## Running Tests Locally

With the `dev` extras installed, run the test suite using the configuration in `[tool.pytest.ini_options]`:

```bash
pytest
```

This picks up `testpaths = ["tests"]` and collects files matching `test_*.py`, classes matching `Test*`, and functions matching `test_*`. The `addopts` setting (`-v --cov=codewiki --cov-report=term-missing`) is applied automatically, producing verbose output with coverage reporting against the `codewiki` package.

Several standalone test scripts also exist at the repository root (for example `test_clustering_integration.py`, `test_fqdn_normalization.py`, `test_module_disambiguation.py`) that can be run directly with `python <script>.py` for targeted manual verification of clustering and normalization behavior outside the main `pytest` suite.

For a broader walkthrough of the testing approach, see [Testing](../testing/README.md).

## Next Steps

Once your environment is configured, [Local Development](./local-development.md) covers the day-to-day workflow for making changes, and [Architecture](../architecture/README.md) explains how the configuration, dependency-analysis, and documentation-generation modules fit together. If you are new to the repository, start with [Quick Start](../../getting-started/quick-start.md) and [First Steps](../../getting-started/first-steps.md) before diving into code changes, and review [Contributing Guidelines](../contributing/guidelines.md) before submitting changes.
