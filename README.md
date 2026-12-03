
<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://shdrojejslhgnojzkzak.supabase.co/storage/v1/object/public/public/doc-orchestrator/logos/1771371901777-lc3cse-logo-openframe-full-dark-bg.png">
    <source media="(prefers-color-scheme: light)" srcset="https://shdrojejslhgnojzkzak.supabase.co/storage/v1/object/public/public/doc-orchestrator/logos/1771372526604-k3y1w-logo-openframe-full-light-bg.png">
    <img alt="OpenFrame" src="https://shdrojejslhgnojzkzak.supabase.co/storage/v1/object/public/public/doc-orchestrator/logos/1771372526604-k3y1w-logo-openframe-full-light-bg.png" width="400">
  </picture>
</div>

<p align="center">
  <a href="LICENSE.md"><img alt="License" src="https://img.shields.io/badge/LICENSE-FLAMINGO%20AI%20Unified%20v1.0-%23FFC109?style=for-the-badge&labelColor=white"></a>
</p>

# CodeWiki

CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository path or a GitHub repository URL, analyzes the codebase's structure and dependencies, builds a language-independent component graph, and uses configurable AI agents to generate hierarchical Markdown documentation automatically.

CodeWiki parses source code with Python's `ast` module and Tree-sitter grammars, builds a dependency graph of components and call relationships, clusters that graph into a documentation hierarchy, and hands each module to an AI agent (built on `pydantic-ai`) that writes the corresponding Markdown page. Agents can call tools that read source files, edit the documentation workspace, generate sub-module pages, and optionally query a remote code-intelligence hub for cross-repository context.

CodeWiki currently has no recorded upstream dependencies on, or downstream consumers from, other repositories in the organization's tracked ecosystem graph — it operates as a standalone Python tool and service.

## Features

- **Multi-language dependency analysis** — analyzers for Python, JavaScript, TypeScript, Java, C, C++, C#, and PHP, so polyglot repositories can be documented from one tool.
- **Language-independent component graph** — files, functions, and components are normalized into a single graph so documentation reflects real call and dependency relationships, not just folder structure.
- **Hierarchical module clustering** — related components are grouped into leaf modules, parent modules, and a repository-level overview, producing a navigable documentation tree.
- **AI agent orchestration with retries and fallback models** — documentation agents are chosen by module complexity, run with request limits, and retried only on transient provider failures (connection errors, rate limits, timeouts).
- **CLI and web interfaces** — use the `codewiki` CLI for local, scriptable generation, or the FastAPI-based web app for browser-driven submissions with job tracking and caching.
- **Git integration** — the CLI can create a timestamped documentation branch, commit generated output, and derive a GitHub compare URL.
- **Static HTML viewer** — the CLI can produce a self-contained `index.html` viewer embedding the module tree and metadata, suitable for local viewing or GitHub Pages.
- **Mermaid diagram validation** — generated Markdown containing Mermaid diagrams is validated during editing, with a bounded retry loop to catch malformed diagrams.
- **Idempotent regeneration** — existing overview and module files are detected so re-running generation skips already-produced pages instead of repeating work.

## Architecture Overview

CodeWiki's generation flow moves from repository intake through dependency analysis, module clustering, AI-agent documentation generation, and output delivery.

```mermaid
flowchart TD
    User["CLI User or Web Browser"] --> Entry["CLI and Web Routes"]
    Entry --> Config["Core Configuration"]
    Entry --> GitHub["GitHub Repository Processing"]
    Entry --> Worker["Background Worker"]
    Entry --> Generator["CLI Documentation Generator"]

    GitHub --> Repository["Local Repository Checkout"]
    Worker --> Repository
    Generator --> Repository

    Repository --> Analysis["Analysis Service"]
    Analysis --> Structure["Repository Structure Analysis"]
    Analysis --> CallGraph["Call Graph Analysis"]
    Structure --> Graph["Dependency Graph"]
    CallGraph --> Graph
    Graph --> Clustering["Module Clustering and Tree Construction"]

    Clustering --> Docs["Documentation Generation"]
    Docs --> Orchestrator["Agent Orchestration"]
    Orchestrator --> Tools["Agent Tools"]
    Orchestrator --> LLM["LLM Services"]
    Tools --> Workspace["Documentation Workspace"]
    LLM --> Workspace

    Workspace --> Output["Hierarchical Markdown Output"]
    Output --> Cache["Documentation Cache"]
    Output --> Viewer["HTML Viewer and Web Responses"]
    Output --> Git["Git Branches and Commits"]
```

Core modules include:

- **CLI Core** (`codewiki/cli`) — coordinates command-line generation, configuration persistence, Git operations, and static HTML viewer creation.
- **CLI Models** (`codewiki/cli/models`) — typed data contracts for configuration and documentation jobs.
- **CLI Utils** (`codewiki/cli/utils`) — terminal logging and progress reporting.
- **Core Configuration** (`codewiki/src/config.py`) — the validated `Config` object shared across CLI, web, analysis, orchestration, and generation workflows.
- **Dependency Analysis** (`codewiki/src/be/dependency_analyzer`) — repository inspection, language-specific parsing, and dependency-graph construction.
- **Agent Orchestration** (`codewiki/src/be/agent_orchestrator.py`) — selects and runs documentation agents per module, with retries and usage limits.
- **Agent Tools** (`codewiki/src/be/agent_tools`) — repository inspection, documentation editing, and optional code-graph integration used by agents.
- **Documentation Generation** (`codewiki/src/be/documentation_generator.py`) — orchestrates graph loading, module ordering, and hierarchical Markdown output.
- **LLM Services** (`codewiki/src/be/llm_services.py`) — builds provider clients and agent models for Anthropic and OpenAI-compatible protocols.
- **Frontend Routes and Models** (`codewiki/src/fe`) — the web API boundary, job status, caching, and documentation viewing for the web application.

## Technology Stack

- **Language/runtime:** Python 3.12+ (see `pyproject.toml`)
- **CLI framework:** `click`, with a `codewiki` console-script entry point
- **Parsing:** Python `ast` plus Tree-sitter grammars for JavaScript, TypeScript, Java, C, C++, C#, and PHP
- **AI agents:** `pydantic-ai`, with provider access through `litellm`, `openai`, and `anthropic` clients
- **Web application:** `fastapi`, `starlette`, `uvicorn`, with Jinja2 template rendering
- **Git integration:** `GitPython`
- **Credential storage:** `keyring` (macOS Keychain, Windows Credential Manager, or Linux Secret Service)
- **Diagram validation:** `mermaid-parser-py` and `mermaid-py` (requires Node.js `>=14.0.0`)
- **Graph utilities:** `networkx`
- **Containerization:** Docker and Docker Compose (`docker/Dockerfile`, `docker/docker-compose.yml`), based on `python:3.12-slim`

## Quick Start

CodeWiki can be installed as a CLI, run from a local Python checkout, or run via Docker Compose.

### Option 1: CLI Install

```bash
# From the root of the repository you want to document, install CodeWiki
pip install -e /path/to/CodeWiki

# Verify installation
codewiki version
```

Configure your model providers — CodeWiki needs a cluster model, a main model, and a fallback model:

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

API keys are stored in your operating system keychain via the `keyring` library, never in plain text. Non-sensitive settings are saved to `~/.codewiki/config.json` by `ConfigManager`.

### Option 2: Run From a Local Checkout

```bash
git clone https://github.com/flamingo-stack/CodeWiki.git
cd CodeWiki
pip install -r requirements.txt
pip install -e .
```

`mermaid-py`, one of the project's dependencies, validates generated Mermaid diagrams and requires Node.js `>=14.0.0` to be installed on your machine.

### Option 3: Run With Docker Compose

```bash
cd docker
docker compose up --build
```

This builds the image from `docker/Dockerfile` and starts the `codewiki` service defined in `docker/docker-compose.yml`. The container exposes the web app on port `8000` (configurable via `APP_PORT`), mounts `../output` for persistent cache and generated docs, and reads environment variables from a `.env` file at the repository root.

### Generate Your First Documentation Run

From inside any Git repository you want documented:

```bash
codewiki generate --verbose
```

This runs dependency analysis, module clustering, and documentation generation, reported through five weighted progress stages. Output is written to `./docs` by default, including hierarchical Markdown files, `module_tree.json`, and `metadata.json`.

## Documentation

📚 See the [Documentation](./docs/README.md) for comprehensive guides.

Starting points:

- [Introduction](./docs/getting-started/introduction.md)
- [Prerequisites](./docs/getting-started/prerequisites.md)
- [Quick Start](./docs/getting-started/quick-start.md)
- [First Steps](./docs/getting-started/first-steps.md)
- [Architecture Reference](./docs/reference/architecture/README.md)
- [Ecosystem Reference](./docs/reference/architecture/ecosystem.md)

---
<div align="center">
  Built with 💛 by the <a href="https://www.flamingo.run/about"><b>flamingo</b></a> team
</div>
