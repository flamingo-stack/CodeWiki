
# Prerequisites

Before you install or run CodeWiki, confirm your machine and accounts meet the requirements below. CodeWiki is a Python-based repository analysis and documentation-generation system: it clones or reads a repository, builds a dependency graph with Tree-sitter-based analyzers, and drives AI agents (via `pydantic-ai`, `litellm`, `openai`, and related SDKs) to write hierarchical Markdown documentation. Everything here is grounded in `pyproject.toml`, `requirements.txt`, `docker/Dockerfile`, `docker/docker-compose.yml`, and `codewiki/src/config.py`.

## Required Software And Versions

| Software | Minimum Version | Why It Is Needed | Source |
| --- | --- | --- | --- |
| Python | 3.12 or newer | Runtime for the CLI (`codewiki/cli/main.py`) and backend (`codewiki/src/be`, `codewiki/src/fe`); `pyproject.toml` declares `requires-python = ">=3.12"` | `pyproject.toml` |
| pip | Bundled with Python 3.12 | Installs the package and `requirements.txt` dependencies | `requirements.txt`, `docker/Dockerfile` |
| Node.js | 14.0.0 or newer | Required at build/runtime by `mermaid-py`, which validates Mermaid diagrams embedded in generated documentation | `pyproject.toml` (`[external]` section), `docker/Dockerfile` |
| Git | Any recent version | Used by `GitPython` (`codewiki/cli/git_manager.py`) to inspect working-directory status, create documentation branches, and commit generated docs; also required for cloning repositories to document | `pyproject.toml` (`GitPython>=3.1.40`), `codewiki/cli/git_manager.py` |
| Docker and Docker Compose | Any recent version supporting the Compose file syntax used | Alternative way to run the web application via `docker/docker-compose.yml`, which builds from `docker/Dockerfile` | `docker/docker-compose.yml` |
| System keychain service | macOS Keychain, Windows Credential Manager, or a Linux Secret Service (GNOME Keyring, KWallet) | The CLI's `ConfigManager` (`codewiki/cli/config_manager.py`) stores per-provider API keys via the `keyring` package | `codewiki/cli/config_manager.py`, `pyproject.toml` (`keyring>=24.0.0`) |

> On Linux without a desktop session, no Secret Service may be registered. `ConfigManager._check_keyring_available()` detects this and `is_configured()` returns `False` until API keys can be stored; `delete_api_keys()` and `clear()` also degrade gracefully when the keyring is unavailable.

### Key Python Dependencies (from `requirements.txt` / `pyproject.toml`)

These are installed automatically by `pip install -r requirements.txt` or by the package's own dependency list, but it helps to know what they provide:

| Dependency | Role |
| --- | --- |
| `click` | Powers the `codewiki` CLI command group (`codewiki/cli/main.py`) |
| `GitPython` | Git operations in `codewiki/cli/git_manager.py` |
| `keyring` | Secure credential storage in `codewiki/cli/config_manager.py` |
| `tree-sitter` and the `tree-sitter-*` language packages (Python, Java, JavaScript, TypeScript, C, C++, C#, PHP) | Language-independent source parsing performed by the dependency analyzers |
| `openai`, `anthropic` (via `litellm`), `pydantic-ai` | LLM provider clients used for documentation generation agents |
| `litellm` | Unified LLM request layer supporting multiple provider APIs |
| `Jinja2` | Template rendering for the frontend (`codewiki/src/fe/template_utils.py`) and HTML viewer |
| `mermaid-parser-py`, `mermaid-py` | Mermaid diagram validation in generated documentation |
| `python-dotenv` | Loads `.env` values consumed by `codewiki/src/config.py` |
| `psutil`, `networkx` | Process/resource inspection and dependency-graph data structures |
| `fastapi`, `uvicorn`, `starlette` | Serve the web application exposed by `codewiki/src/fe` |

## System Requirements

| Resource | Requirement |
| --- | --- |
| Operating system | Any OS that supports Python 3.12, Git, Node.js, and (for CLI credential storage) a system keychain: macOS, Windows, or Linux with a Secret Service implementation |
| Disk space | Enough free space for cloned repositories plus generated output under `output/` (`output/cache`, `output/temp`, `output/docs`, `output/dependency_graphs`), as created by `docker/Dockerfile` and referenced by `codewiki/src/fe/config.py` |
| Network access | Outbound HTTPS access to your configured LLM provider endpoints (for example `https://api.openai.com/v1` or `https://api.anthropic.com/v1`) and to GitHub when cloning remote repositories |
| Port availability | The web application defaults to host `127.0.0.1` and port `8000` (`WebAppConfig.DEFAULT_HOST`, `WebAppConfig.DEFAULT_PORT` in `codewiki/src/fe/config.py`); the Docker Compose service also publishes port `8000` by default via `${APP_PORT:-8000}:8000` |
| Git repository (for CLI generation) | A working directory that is a valid Git repository when using `--create-branch` workflows, since `GitManager.__init__` in `codewiki/cli/git_manager.py` raises an error for a non-Git directory |

## Account And Access Requirements

CodeWiki does not use GitHub Issues or Discussions; community support happens on the OpenMSP Slack community. Keep the following accounts and credentials ready before generating documentation:

| Requirement | Purpose |
| --- | --- |
| LLM provider account and API key for the **cluster** model | Used for module clustering/organization decisions |
| LLM provider account and API key for the **main** model | Used for primary documentation generation |
| LLM provider account and API key for the **fallback** model | Used when the primary generation path needs a fallback |
| GitHub account (optional) | Needed only if you intend to clone private repositories or push generated documentation branches; `GitManager.get_github_pr_url()` in `codewiki/cli/git_manager.py` also builds comparison URLs for GitHub remotes |
| OpenMSP Slack community access | For questions, support, and discussion instead of GitHub Issues/Discussions — join via [openmsp.ai](https://www.openmsp.ai/) |

All three provider roles (cluster, main, fallback) require **non-empty API keys**; `Config.from_cli` and `Config.from_args` in `codewiki/src/config.py` both fail validation immediately if any of the three keys is missing.

## Environment Variables Needed

CodeWiki reads its runtime configuration from environment variables (loaded via `python-dotenv`, see `load_dotenv()` in `codewiki/src/config.py`) when running the backend directly (`codewiki/src/be/main.py`) or the web application. The CLI instead persists settings to `~/.codewiki/config.json` plus keyring-stored secrets (see `codewiki/cli/config_manager.py`), but the same environment-variable path is used under the hood for web jobs and direct backend runs.

### Required For Backend / Web-App Execution (`Config.from_args`, `Config.from_web_job`)

| Variable | Required | Description |
| --- | --- | --- |
| `CLUSTER_API_KEY` | Yes | API key for the clustering-model provider |
| `MAIN_API_KEY` | Yes | API key for the main/generation-model provider |
| `FALLBACK_API_KEY` | Yes | API key for the fallback-model provider |
| `FALLBACK_MODEL` | Yes | Name of the fallback model; `Config.from_args` raises `ValueError` if unset |
| `MAIN_MODEL` | No (defaults to `claude-sonnet-4`) | Name of the primary generation model |
| `CLUSTER_MODEL` | No (defaults to the value of `MAIN_MODEL`) | Name of the clustering model |
| `LLM_BASE_URL` | No (defaults to `http://0.0.0.0:4000/`) | Base URL applied to all three providers (cluster, main, fallback) in `from_args`/`from_web_job` |

### Used By The Docker Compose Deployment

| Variable | Required | Description |
| --- | --- | --- |
| `APP_PORT` | No (defaults to `8000`) | Host port mapped to the container's port `8000` in `docker/docker-compose.yml` |

`docker-compose.yml` also loads a `.env` file from the repository root (`env_file: ../.env`), so the variables above can be placed there instead of exporting them in the shell.

### CLI Context (Stored, Not Environment)

When using the `codewiki` CLI, per-provider API keys and model settings are set once with `codewiki config set` (see `codewiki/cli/commands/config.py`) and stored by `ConfigManager`:

- API keys go into the system keyring under the service name `codewiki`, with accounts `cluster_api_key`, `main_api_key`, and `fallback_api_key`.
- Non-secret settings (models, base URLs, token limits, temperatures, output directory) are saved to `~/.codewiki/config.json`.

> Deprecated single-provider CLI options (`--base-url`, `--api-path`, `--api-version`, `--max-token-field`, `--max-tokens`) were removed in favor of per-provider flags such as `--cluster-base-url`, `--main-base-url`, `--fallback-base-url`. Using a deprecated flag raises a `click.UsageError` with migration guidance, as implemented in `codewiki/cli/commands/config.py`.

## Verification Commands

Run these checks before generating documentation, whether you plan to use the CLI, the backend script directly, or the Docker Compose setup.

### Check Python Version

```bash
python3 --version
```

Confirm the output reports `3.12` or newer, matching `requires-python = ">=3.12"` in `pyproject.toml`.

### Check Node.js Version

```bash
node --version
```

Confirm the output is `14.0.0` or newer; this satisfies the `mermaid-py` build requirement declared under `[external]` in `pyproject.toml`.

### Check Git Is Installed And The Directory Is A Repository

```bash
git --version
git status
```

If `git status` reports "not a git repository," CLI branch-creation workflows in `codewiki/cli/git_manager.py` will fail with a "Not a git repository" error until you run `git init` or point the CLI at an actual Git checkout.

### Check Docker And Compose (If Using The Containerized Workflow)

```bash
docker --version
docker compose version
```

### Verify Python Package Installation

```bash
pip install -r requirements.txt
python3 -c "import click, git, keyring, tree_sitter, openai, litellm, pydantic_ai; print('dependencies OK')"
```

A successful import of these modules confirms the core CLI, Git, keyring, parsing, and LLM-client dependencies from `requirements.txt` and `pyproject.toml` are installed.

### Verify The CLI Entry Point

```bash
codewiki version
```

This should print the CLI version banner defined in `codewiki/cli/main.py` (`CodeWiki CLI v<version>`). If the command is not found, confirm the package was installed (for example with `pip install -e .` against `pyproject.toml`, which registers the `codewiki` console script).

### Verify Required Environment Variables (Backend / Web-App Path)

```bash
python3 -c "import os; required = ['CLUSTER_API_KEY', 'MAIN_API_KEY', 'FALLBACK_API_KEY', 'FALLBACK_MODEL']; missing = [v for v in required if not os.getenv(v)]; print('Missing:', missing) if missing else print('All required variables set')"
```

Run this after exporting the variables or after populating a `.env` file at the repository root, since `codewiki/src/config.py` calls `load_dotenv()` on import.

### Verify CLI Configuration And Keyring Access

```bash
codewiki config set --cluster-api-key <your-key> --main-api-key <your-key> --fallback-api-key <your-key> \
  --cluster-model <model> --main-model <model> --fallback-model <model> \
  --cluster-base-url <url> --main-base-url <url> --fallback-base-url <url>
```

If your system lacks an accessible keychain (common on headless Linux), `ConfigManager.save()` raises a `ConfigurationError` indicating the system keychain is unavailable; install or start a Secret Service provider (GNOME Keyring or KWallet) before retrying.

### Verify The Web Application Health Endpoint (Docker Compose)

```bash
docker compose -f docker/docker-compose.yml up -d
curl -f http://localhost:8000/
```

This mirrors the `HEALTHCHECK` defined in `docker/Dockerfile`, which curls `http://localhost:8000/` to confirm the web app is serving requests.

## Next Steps

Once every command above succeeds, continue with the environment setup and local-development guides to install CodeWiki itself and generate your first documentation run.
