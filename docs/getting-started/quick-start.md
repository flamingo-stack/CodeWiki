
# Quick Start

CodeWiki transforms a code repository into hierarchical, AI-generated Markdown documentation. It analyzes a repository's structure and call graph, clusters related code into modules, and runs configurable language-model agents to write documentation for each module. This page gets you from a clean checkout to a first generated documentation set in about five minutes.

> For background on what CodeWiki is and how its pieces fit together, see [Introduction](./introduction.md) and the [Architecture Overview](../reference/architecture/README.md).

## TL;DR Installation

CodeWiki is a Python 3.12+ project (see `pyproject.toml`) distributed as the `codewiki` package with a `codewiki` console-script entry point. You can run it three ways: installed as a CLI, as a local Python checkout, or via Docker Compose. Pick the one that matches your workflow.

### Option 1: CLI Install (Recommended for Documenting a Repository)

```bash
# From the root of the repository you want to document, install CodeWiki
pip install -e /path/to/CodeWiki

# Verify installation
codewiki version
```

`codewiki version` should print the CLI version and confirm the tool is on your `$PATH`.

Next, configure your model providers (CodeWiki needs a cluster model, a main model, and a fallback model — see `codewiki/cli/commands/config.py`):

```bash
codewiki config set \
  --cluster-api-key <your-cluster-api-key> \
  --main-api-key <your-main-api-key> \
  --fallback-api-key <your-fallback-api-key> \
  --cluster-base-url https://api.anthropic.com/v1 \
  --main-base-url https://api.anthropic.com/v1 \
  --fallback-base-url https://api.anthropic.com/v1 \
  --cluster-model claude-sonnet-4 \
  --main-model claude-sonnet-4 \
  --fallback-model glm-4p5
```

API keys are stored in your operating system keychain (macOS Keychain, Windows Credential Manager, or Linux Secret Service) via the `keyring` library, never in plain text. Non-sensitive settings (model names, token limits, base URLs) are saved to `~/.codewiki/config.json` by `ConfigManager` (`codewiki/cli/config_manager.py`).

### Option 2: Run from a Local Checkout

```bash
git clone https://github.com/flamingo-stack/CodeWiki.git
cd CodeWiki
pip install -r requirements.txt
pip install -e .
```

This installs the pinned dependency set from `requirements.txt` (tree-sitter parsers, `pydantic-ai`, `litellm`, `GitPython`, `click`, etc.) alongside the editable `codewiki` package defined in `pyproject.toml`.

> `mermaid-py`, one of the project's dependencies, validates generated Mermaid diagrams and requires Node.js `>=14.0.0` to be installed on your machine (see the `[external]` section of `pyproject.toml`).

### Option 3: Run with Docker Compose

If you prefer not to install Python dependencies locally, use the provided Docker setup:

```bash
cd docker
docker compose up --build
```

This builds the image from `docker/Dockerfile` (Python 3.12-slim, with `git`, `curl`, `node`, and `npm` installed) and starts the `codewiki` service defined in `docker/docker-compose.yml`. The container exposes the web app on port `8000` (configurable via `APP_PORT`), mounts `../output` for persistent cache and generated docs, and reads environment variables from a `.env` file at the repository root. A health check polls `http://localhost:8000/`.

For a deeper walkthrough of each path, see [Run CodeWiki with Docker Compose](./how-to/run-codewiki-with-docker-compose.md), [Run the CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md), and [Configure the CodeWiki CLI](./how-to/configure-the-codewiki-cli.md).

## Basic "Hello World" Example

The simplest way to see CodeWiki work is to generate documentation for a Git repository using the CLI's `generate` command (`codewiki/cli/commands/generate.py`).

1. Make sure your configuration is complete:

```bash
codewiki config set --main-model <model> --cluster-model <model> --fallback-model <model> \
  --main-api-key <key> --cluster-api-key <key> --fallback-api-key <key>
```

2. `cd` into any Git repository you want documented (CodeWiki documents the repository it runs in):

```bash
cd /path/to/your/project
```

3. Run `generate` with verbose output so you can watch each stage:

```bash
codewiki generate --verbose
```

Internally, `generate_command` performs these steps, each reported through the five weighted stages tracked by `ProgressTracker` (`codewiki/cli/utils/progress.py`):

1. **Validate configuration** — loads `~/.codewiki/config.json` and the keyring-stored API keys through `ConfigManager`.
2. **Validate repository** — confirms the current directory is a usable repository and detects languages present, via `validate_repository` in `codewiki/cli/utils/repo_validator.py`.
3. **Dependency Analysis** — `DocumentationGenerator` (`codewiki/src/be/documentation_generator.py`) builds a dependency graph of your code's files, functions, and components.
4. **Module Clustering** — related components are grouped into a hierarchical module tree (`codewiki/src/be/cluster_modules.py`), cached as `module_tree.json` in the output directory so repeat runs are cheaper.
5. **Documentation Generation** — `AgentOrchestrator` (`codewiki/src/be/agent_orchestrator.py`) runs a documentation agent per module, writing Markdown pages.
6. **Finalization** — `metadata.json` and generation statistics are written to the output directory.

If you want to try the fully-featured documentation-generation workflow this project itself uses, see [Generate Documentation for a Repository using the CodeWiki CLI](./how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md).

### A Minimal, Customized Run

You can scope and steer generation with CLI flags rather than documenting everything:

```bash
codewiki generate \
  --include "*.py" \
  --exclude "*test*,*Tests*" \
  --focus "src/core" \
  --doc-type developer \
  --instructions "Focus on public APIs and include usage examples" \
  --output docs
```

- `--include` / `--exclude` — comma-separated file patterns (`codewiki/cli/commands/generate.py`).
- `--focus` — comma-separated modules or paths to prioritize.
- `--doc-type` — one of `api`, `architecture`, `user-guide`, `developer`.
- `--output` — output directory for generated documentation (defaults to `docs`).

> Note: the `--additional-paths` option has been removed. CodeWiki documents only the repository it runs in; cross-repository information is read through the hub's code-graph tools rather than by pointing the CLI at extra local paths.

## Expected Output and Results

A successful run produces a documentation workspace under your chosen output directory (`docs` by default). Based on what `DocumentationGenerator` and `CLIDocumentationGenerator` produce (`codewiki/src/be/documentation_generator.py`, `codewiki/cli/adapters/doc_generator.py`), expect:

- Hierarchical Markdown files, one per module, written to nested directories named after the module tree.
- `module_tree.json` — the persisted module hierarchy, shared across subsequent runs and reused for idempotent regeneration.
- `metadata.json` — generation metadata such as the main model used, a timestamp, the commit identifier, and statistics (total components analyzed, leaf-node count, maximum depth).
- Optionally, a static `index.html` viewer (when `--github-pages` is passed), generated by `HTMLGenerator` (`codewiki/cli/html_generator.py`) from the packaged `github_pages/viewer_template.html` template.
- Optionally, a separate directory of extracted Mermaid `.mmd` diagram files when `--diagrams-output` is supplied.

In the terminal, with `--verbose`, you will see output similar to:

```text
✓ Configuration valid
✓ Repository valid: your-project
✓ Output directory: /path/to/your/project/docs
[1/5] Dependency Analysis
[2/5] Module Clustering
[3/5] Documentation Generation
✓ Generating modules [####################] 100%
[4/5] HTML Generation
[5/5] Finalization
```

Exact wording depends on verbosity and which optional stages (HTML generation, diagrams extraction) were requested. Re-running `generate` on an unchanged repository is largely idempotent: `AgentOrchestrator.process_module` skips modules whose overview or page files already exist, and the cached `module_tree.json` avoids repeating the clustering step unless `--no-cache` is passed.

To inspect what was produced, open the generated Markdown files directly, or — if you generated the HTML viewer — open `index.html` in a browser. See [View Generated Documentation Output](./how-to/view-generated-documentation-output.md) for details on navigating the output.

### If You Used Docker Compose Instead

After `docker compose up --build` finishes starting the `codewiki` service, the web app listens on `http://localhost:8000` (or your configured `$APP_PORT`). Generated documentation and cache data persist to the `../output` directory on the host, mounted into the container. See [Run CodeWiki with Docker Compose](./how-to/run-codewiki-with-docker-compose.md) and [Run the CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md) for the web-app request flow.

## Next Steps

Once you have a documentation run completing successfully, here is where to go deeper:

- Walk through the full, option-by-option CLI workflow in [Generate Documentation for a Repository using the CodeWiki CLI](./how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md).
- Tune model providers, token budgets, temperature, and agent instructions in [Configure the CodeWiki CLI](./how-to/configure-the-codewiki-cli.md).
- If you prefer a browser-driven workflow with job tracking and caching, follow [Run the CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md) or [Run CodeWiki with Docker Compose](./how-to/run-codewiki-with-docker-compose.md).
- Learn how to read, browse, and publish the generated Markdown and HTML in [View Generated Documentation Output](./how-to/view-generated-documentation-output.md).
- Understand how modules are selected and agents are orchestrated in [Agent Orchestration](../reference/architecture/agent-orchestration/agent-orchestration.md) and the broader [Architecture Overview](../reference/architecture/README.md).
- Before contributing changes, review [Development Setup](../development/README.md), [Local Development](../development/setup/local-development.md), and [Contributing Guidelines](../development/contributing/guidelines.md).

If you run into configuration or repository-validation errors along the way, [Prerequisites](./prerequisites.md) and [First Steps](./first-steps.md) cover the setup assumptions this quick start builds on.
