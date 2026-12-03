# CodeWiki

## Purpose

CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository or GitHub URL, analyzes its structure and dependencies, builds a language-independent component graph, and uses configurable language-model agents to generate hierarchical Markdown documentation.

The repository supports both:

- A command-line workflow for generating, committing, and publishing documentation.
- A web application for submitting repositories, tracking background jobs, caching results, and viewing generated documentation.

## Architecture Overview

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

## End-to-End Workflow

1. **Repository intake** — CLI or web routes receive a local path or GitHub repository URL.
2. **Configuration** — Core configuration combines provider settings, model limits, output paths, repository options, and agent instructions.
3. **Repository preparation** — GitHub processing clones the repository when necessary and supports shallow or commit-specific checkouts.
4. **Dependency analysis** — Repository structure and language-specific analyzers discover files, functions, components, and call relationships.
5. **Graph construction** — Dependency utilities normalize identifiers, resolve relationships, persist graph data, and select documentation entry points.
6. **Documentation planning** — Module clustering creates a hierarchy of leaf modules, parent modules, and repository-level overviews.
7. **Agent execution** — Agent orchestration selects agents based on module complexity, supplies repository context, invokes agent tools, applies retries and fallbacks, and merges module-tree changes safely.
8. **Documentation output** — Documentation generation writes leaf pages, parent overviews, repository summaries, metadata, and generation statistics.
9. **Delivery** — The CLI can create commits and comparison URLs, while the web application caches results and renders Markdown through its viewer.

## Core Modules

### CLI Core

Path: `codewiki/cli`

Coordinates command-line generation, configuration persistence, Git operations, progress reporting, and static HTML viewer creation.

Key components include:

- `CLIDocumentationGenerator`
- `ConfigManager`
- `GitManager`
- `HTMLGenerator`

### CLI Models

Path: `codewiki/cli/models`

Defines typed data contracts for persistent configuration and documentation jobs, including generation options, model settings, lifecycle status, statistics, and serialization.

### CLI Utils

Path: `codewiki/cli/utils`

Provides terminal logging and progress reporting. Its documented sub-modules are:

- [Logging](cli-utils/logging/logging.md)
- [Progress](cli-utils/progress/progress.md)

### Core Configuration

Path: `codewiki/src/config.py`

Provides the validated `Config` object used across CLI, web, analysis, orchestration, and generation workflows.

### Dependency Analysis Core

Path: `codewiki/src/be/dependency_analyzer/analysis`

Coordinates repository inspection, filtered file-tree construction, call-graph analysis, language-specific parsing, README loading, and cleanup of temporary repositories.

### Dependency Analyzers

Path: `codewiki/src/be/dependency_analyzer/analyzers`

Converts Python, JavaScript, TypeScript, PHP, and other supported source files into language-independent nodes and call relationships using Python AST and Tree-sitter analyzers.

### Dependency Analyzer Utils

Path: `codewiki/src/be/dependency_analyzer`

Provides graph models, identifier normalization, relationship resolution, persistence, validation, clustering support, and leaf-component selection.

### Agent Orchestration

Path: `codewiki/src/be/agent_orchestrator.py`

Runs documentation agents for individual modules, chooses agents by complexity, supplies context, manages retries and usage limits, and merges generated module-tree changes.

[Agent Orchestration implementation](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_orchestrator.py)

### Agent Tools

Path: `codewiki/src/be/agent_tools`

Provides repository inspection, documentation editing, dependency context, and optional code-graph integration for agent runs.

Core source files include:

- [`code_graph.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/code_graph.py)
- [`deps.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/deps.py)
- [`str_replace_editor.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/str_replace_editor.py)

### Documentation Generation

Path: `codewiki/src/be/documentation_generator.py`

Orchestrates graph loading, module ordering, leaf-page generation, parent and repository overviews, hierarchical output, metadata, and generation statistics.

[Documentation Generation implementation](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/documentation_generator.py)

### LLM Services

Path: `codewiki/src/be/llm_services.py`

Builds provider clients and agent models, supports Anthropic and OpenAI-compatible protocols, applies stage-specific settings, records usage, and manages main-model and fallback-model requests.

### Frontend Routes and Models

Path: `codewiki/src/fe`

Provides the web API boundary, repository submissions, job status responses, cache metadata, documentation viewing, and template rendering.

Important areas include:

- `routes.py` — HTTP request handling and documentation viewing.
- `models.py` — repository, job, and cache data contracts.
- `background_worker.py` — asynchronous job execution.
- `cache_manager.py` — generated-documentation caching.
- `github_processor.py` — GitHub URL validation and repository cloning.
- `template_utils.py` — Jinja2 rendering and navigation helpers.

### Shared Utils

Path: `codewiki/src/utils.py`

Provides synchronous filesystem primitives for creating directories, reading and writing JSON, and handling text files through `FileManager`.

[Shared Utils implementation](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/utils.py)

## Output

CodeWiki produces a documentation workspace containing:

- Repository and module overview Markdown files.
- Leaf-module documentation generated from source components.
- A persisted dependency graph and module tree.
- Generation metadata and statistics.
- Optional static HTML output for local viewing or GitHub Pages.
- Optional Git branches and commits containing generated documentation.