## First Steps

This page picks up right after you have installed CodeWiki — whether through the CLI (`pip install codewiki` style setup followed by `codewiki config set` / `codewiki generate`), or by running the web application via Docker Compose (`docker/docker-compose.yml`). It walks through the first things to check, the configuration you should put in place immediately, a tour of the key features, and where to ask for help.

If you have not yet installed CodeWiki, start with [Introduction](./introduction.md), [Prerequisites](./prerequisites.md), and [Quick Start](./quick-start.md) first.

> **Scope note:** CodeWiki documents only the repository it is run against. Cross-repository code intelligence (reading definitions that live in *other* repositories) is handled separately through the Flamingo hub's code-graph tools, described below under "Exploring Key Features."

---

## The First 5 Things To Do

### 1. Confirm the CLI Is Installed and Runnable

Check that the `codewiki` command resolves and reports a version:

```bash
codewiki version
```

This should print the CLI version along with a short description ("Python-based documentation generator using AI analysis"). The command is wired up in `codewiki/cli/main.py`, which registers the `config` and `generate` command groups on top of a Click application group.

If the command is not found, re-check your installation method — the package metadata (`pyproject.toml`) declares the console entry point `codewiki = "codewiki.cli.main:cli"`.

### 2. Decide: CLI Workflow or Web Application

CodeWiki ships two independent ways to generate documentation:

| Mode | Entry point | Best for |
| --- | --- | --- |
| CLI | `codewiki generate` (see `codewiki/cli/main.py`, `codewiki/cli/commands/generate.py`) | Running documentation generation from inside a local git repository, with optional branch creation and GitHub Pages output |
| Web application | `docker/docker-compose.yml`, or `codewiki/run_web_app.py` directly | Submitting a GitHub repository URL through a browser, tracking background jobs, and browsing cached results |

Decide which mode matches your workflow before configuring credentials, since the configuration storage differs between the two (CLI uses the system keyring and `~/.codewiki/config.json`; the web app reads environment variables through `codewiki/src/config.py`'s `from_web_job`/`from_args` paths).

Full walkthroughs for each mode continue in:
- [Run CodeWiki With Docker Compose](./how-to/run-codewiki-with-docker-compose.md)
- [Run The CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md)
- [Configure The CodeWiki CLI](./how-to/configure-the-codewiki-cli.md)

### 3. Set Your LLM Provider Credentials

CodeWiki needs three model "roles" configured before it can generate anything: a **cluster** model (module clustering/decomposition), a **main** model (primary documentation generation), and a **fallback** model (used when the main generation path needs a fallback). All three require their own API key.

For the CLI, this is a single command:

```bash
codewiki config set \
  --cluster-api-key <key> --main-api-key <key> --fallback-api-key <key> \
  --cluster-base-url <url> --main-base-url <url> --fallback-base-url <url> \
  --cluster-model <model> --main-model <model> --fallback-model <model>
```

`ConfigManager` (`codewiki/cli/config_manager.py`) stores the three API keys in your system keyring (macOS Keychain, Windows Credential Manager, or Linux Secret Service) under the `codewiki` service name, and writes the remaining non-secret settings to `~/.codewiki/config.json`.

For the web application, the equivalent settings are read from environment variables by `Config.from_args`/`from_web_job` in `codewiki/src/config.py`: `MAIN_MODEL`, `CLUSTER_MODEL`, `LLM_BASE_URL`, `FALLBACK_MODEL`, `CLUSTER_API_KEY`, `MAIN_API_KEY`, and `FALLBACK_API_KEY`. All three API keys are required — generation fails fast with a descriptive `ValueError` if any is missing.

Continue with [Configure The CodeWiki CLI](./how-to/configure-the-codewiki-cli.md) for the full set of configurable options (temperatures, token limits, per-provider max-token field names, and so on).

### 4. Validate Your Configuration

Before pointing CodeWiki at a real repository, confirm the configuration is actually complete:

```bash
codewiki generate
```

Running `generate` without a complete configuration raises a `ConfigurationError` from `codewiki/cli/commands/generate.py`, with a direct suggestion to run `codewiki config set`. `ConfigManager.is_configured()` requires both a loaded `Configuration` object and all three provider API keys to be present — a configuration file can load successfully while still being incomplete for generation, so this check matters even if `config.json` already exists.

### 5. Run Your First Generation on a Real Repository

From inside the root of a git repository you want documented:

```bash
codewiki generate
```

By default, output goes to `./docs`. The CLI checks that the target is a writable, non-empty-safe output directory, detects whether you're inside a git repository (git features such as `--create-branch` require one), and then runs the backend pipeline: dependency analysis, module clustering, documentation generation, and optional HTML viewer generation. Progress is reported in four stages through `ProgressTracker`, and `--verbose` surfaces per-stage debug detail.

Two useful first-run variants:

```bash
# See exactly what the CLI would generate before committing to a full run
codewiki generate --verbose

# Scope generation to specific file types if your repo is multi-language
codewiki generate --include "*.py" --exclude "*Tests*,test_*"
```

Continue with [Generate Documentation For A Repository Using The CodeWiki CLI](./how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md) for the complete option reference, and [View Generated Documentation Output](./how-to/view-generated-documentation-output.md) to browse what was produced.

---

## Common Initial Configuration

Once the three required model roles and API keys are set, a few settings are worth reviewing before your first large run:

### Token and Depth Limits

`Configuration` (`codewiki/cli/models/config.py`) and the backend `Config` (`codewiki/src/config.py`) both expose per-provider token budgets and a decomposition depth:

| Setting | CLI flag | Default |
| --- | --- | --- |
| Cluster model max tokens | `--cluster-max-tokens` | 128000 |
| Main model max tokens | `--main-max-tokens` | 128000 |
| Fallback model max tokens | `--fallback-max-tokens` | 64000 |
| Max tokens per module (clustering) | `--max-token-per-module` | 36369 |
| Max tokens per leaf module | `--max-token-per-leaf-module` | 16000 |
| Max hierarchical decomposition depth | `--max-depth` | 2 |

Raise `--max-token-per-module` for large modules in bigger repositories, or lower `--max-depth` if you want a flatter documentation tree.

### Temperature and Token-Field Compatibility

Each provider role (cluster/main/fallback) has independent temperature and temperature-support settings (`--cluster-temperature`, `--main-temperature-supported`, etc.), plus a max-token *parameter name* setting (`--cluster-max-token-field`, accepting either `max_tokens` or `max_completion_tokens`). This exists because different LLM providers expect different request parameter names — set this explicitly if your provider rejects the default.

### Agent Instructions

You can steer what the documentation agent emphasizes using `AgentInstructions` (`codewiki/cli/models/config.py`), available both as persistent CLI settings and per-run flags:

```bash
codewiki generate --doc-type architecture --focus "src/core,src/api" \
  --instructions "Focus on public APIs and include usage examples"
```

Supported `--doc-type` values are `api`, `architecture`, `user-guide`, and `developer`; each maps to specific prompt guidance in `Config.get_prompt_addition()`. Runtime flags merge with any persisted `agent_instructions` in `~/.codewiki/config.json`, with runtime values taking precedence field by field.

### Output and Diagrams Location

Generation defaults to `./docs`, but you can redirect output and separate Mermaid diagrams:

```bash
codewiki generate --output ./my-docs --diagrams-output ./my-docs/diagrams
```

When `--diagrams-output` is set, Mermaid diagrams are extracted from the generated Markdown into standalone `.mmd` files with an index README, which is useful if you want diagrams reviewed or embedded separately from prose documentation.

### Git Integration (Optional)

If you want generated documentation placed on its own branch:

```bash
codewiki generate --create-branch --github-pages
```

`GitManager` (`codewiki/cli/git_manager.py`) refuses to branch from a dirty working directory unless explicitly forced, creates a timestamped `docs/codewiki-YYYYMMDD-HHMMSS` branch, and can derive a GitHub compare URL from the repository's `origin` remote (HTTPS and SSH remotes are both supported; non-GitHub remotes return no URL). Combine this with `--github-pages` to also produce a static `index.html` viewer suitable for GitHub Pages, via `HTMLGenerator` (`codewiki/cli/html_generator.py`).

### Web Application Defaults

If you are running the web app instead of the CLI, review `WebAppConfig` (`codewiki/src/fe/config.py`) for operational defaults before your first submission:

| Setting | Default |
| --- | --- |
| `CACHE_DIR` | `./output/cache` |
| `TEMP_DIR` | `./output/temp` |
| `OUTPUT_DIR` | `./output` |
| `QUEUE_SIZE` | 100 |
| `CACHE_EXPIRY_DAYS` | 365 |
| `JOB_CLEANUP_HOURS` | 24000 |
| `RETRY_COOLDOWN_MINUTES` | 3 |
| `DEFAULT_HOST` / `DEFAULT_PORT` | `127.0.0.1` / `8000` |
| `CLONE_TIMEOUT` / `CLONE_DEPTH` | 300 seconds / 1 (shallow clone) |

`WebAppConfig.ensure_directories()` must run before any component writes cache, temp, or output files — if you are wiring the app up yourself rather than through Docker Compose, confirm this step happens at startup.

---

## Exploring Key Features

### Submitting and Tracking a Documentation Job (Web App)

The web interface (`codewiki/src/fe/routes.py`, class `WebRoutes`) accepts a GitHub repository URL and optional commit ID through a form, normalizes the URL, and either:
- reuses an existing queued/processing job,
- serves a cached result instantly if one already exists for that repository, or
- enqueues a new job and hands it to the `BackgroundWorker`.

Job status is exposed as JSON (`get_job_status`) with lifecycle fields (`status`, `progress`, `error_message`, timestamps, `docs_path`, `main_model`, `commit_id`), and completed jobs redirect to a static viewer at `/static-docs/{job_id}/`. This is the feature to explore if you want a shareable, browsable way to request documentation without touching the CLI.

### Browsing Generated Documentation

Once generation completes — from either mode — you get a documentation workspace containing Markdown pages, a persisted module tree (`module_tree.json`), generation metadata (`metadata.json`), and, optionally, a static HTML viewer (`index.html`) or extracted Mermaid diagrams. The web app's `serve_generated_docs` route (`codewiki/src/fe/routes.py`) renders any Markdown file within that workspace as HTML, defaulting to `overview.md`, with path-traversal protection and job-ID format validation built in.

See [View Generated Documentation Output](./how-to/view-generated-documentation-output.md) for how to open and navigate the result either way.

### How Documentation Gets Generated: the Pipeline

Under the hood, both the CLI and the web app funnel into the same backend pipeline, summarized in [CodeWiki architecture overview](../reference/architecture/README.md):

1. Repository intake (local path or GitHub URL).
2. Configuration assembly (`Config`, `codewiki/src/config.py`).
3. Repository preparation (cloning when needed).
4. Dependency analysis across supported languages.
5. Dependency graph construction.
6. Module clustering into a documentation hierarchy.
7. Agent execution — one or more AI agents per module, coordinated by [Agent Orchestration](../reference/architecture/agent-orchestration/agent-orchestration.md).
8. Documentation output (Markdown, metadata, module tree).
9. Delivery (Git commit/branch, or web caching and viewing).

If you want to understand *why* a given module was documented the way it was, Agent Orchestration is the place to look: it decides whether a module is "complex" (spans more than one source file, gets a sub-module-generating agent) or a "leaf" (single file, no decomposition), and it merges concurrently generated module-tree changes safely using a locked graft operation.

### Code-Reading and Editing Tools Available to the Agent

The documentation agent itself relies on [Agent Tools](../reference/architecture/agent-tools/agent-tools.md) for three things: reading your repository's source (read-only, via the `str_replace_editor` tool's `view` command), writing/editing generated Markdown (via `create`, `str_replace`, `insert`, and `undo_edit`), and optionally reaching cross-repository code intelligence through the Flamingo hub when `HUB_BASE_URL`, `WEBHOOK_SECRET`, and `GITHUB_REPOSITORY` are configured in the environment. If the hub is not configured or unreachable, generation proceeds with local tools only — this is a non-fatal degradation, not a failure.

### Supported Languages

Dependency analysis (`codewiki/src/be/dependency_analyzer/analyzers/`) covers Python, Java, JavaScript, TypeScript, PHP, C, C++, and C# through a mix of Python's own AST and Tree-sitter grammars (declared in `pyproject.toml`: `tree-sitter-python`, `tree-sitter-java`, `tree-sitter-javascript`, `tree-sitter-typescript`, `tree-sitter-c`, `tree-sitter-cpp`, `tree-sitter-c-sharp`, `tree-sitter-php`). If your repository mixes languages, the `--include`/`--exclude` flags on `generate` let you scope analysis explicitly (for example `--include "*.cs" --exclude "*Tests*,*Specs*"` for a C# project).

### Idempotent Reruns

Both the orchestrator and the CLI generator are deliberately conservative about re-running work: an existing overview or module Markdown file causes that unit of work to be skipped rather than regenerated, and a retried agent run reuses the set of already-finished sub-modules instead of repeating them. If you rerun `codewiki generate` against a repository that already has `./docs` populated, you'll be prompted to overwrite unless you pass `--force` (useful in CI) or `--no-cache` to force full regeneration.

---

## Where to Get Help

CodeWiki and the broader OpenFrame/Flamingo project do not use GitHub Issues or GitHub Discussions for support. All community support, questions, and discussion happen on the **OpenMSP Slack community**:

- Website: [openmsp.ai](https://www.openmsp.ai/)
- Slack invite: [join.slack.com/t/openmsp/shared_invite/zt-36bl7mx0h-3~U2nFH6nqHqoTPXMaHEHA](https://join.slack.com/t/openmsp/shared_invite/zt-36bl7mx0h-3~U2nFH6nqHqoTPXMaHEHA)

For deeper technical material once you are past initial setup:

- Architecture reference: [CodeWiki architecture overview](../reference/architecture/README.md) and its sub-pages under `docs/reference/architecture/`.
- Local development environment setup: [Development overview](../development/README.md), [Environment setup](../development/setup/environment.md), [Local development](../development/setup/local-development.md).
- Security practices: [Security](../development/security/README.md).
- Testing: [Testing](../development/testing/README.md).
- Contributing: [Contributing guidelines](../development/contributing/guidelines.md).

> Learn more about the broader products this tooling supports at [flamingo.run](https://flamingo.run) (the MSP platform) and [openframe.ai](https://openframe.ai) / [flamingo.run/openframe](https://www.flamingo.run/openframe) (the unified AI-driven MSP tooling platform).

---

## Recap: Linking First Steps to Deeper How-To Guides

Each task introduced above continues into a focused how-to guide:

- Installing and running via containers → [Run CodeWiki With Docker Compose](./how-to/run-codewiki-with-docker-compose.md)
- Running the web app without containers → [Run The CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md)
- Setting up CLI credentials and defaults in depth → [Configure The CodeWiki CLI](./how-to/configure-the-codewiki-cli.md)
- Running your first real generation with the full flag reference → [Generate Documentation For A Repository Using The CodeWiki CLI](./how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md)
- Browsing what generation produced → [View Generated Documentation Output](./how-to/view-generated-documentation-output.md)
