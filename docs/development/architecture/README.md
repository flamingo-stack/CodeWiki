
# Architecture Overview

CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository or GitHub URL, analyzes its structure and dependencies, builds a language-independent component graph, and uses configurable language-model agents to generate hierarchical Markdown documentation. It ships both a command-line workflow and a web application.

> The organization's code-graph tooling currently reports no upstream dependencies pinned by another repository and no downstream consumers recorded for CodeWiki (coverage: partial — see `get_repo_ecosystem`). CodeWiki is therefore documented here as a standalone system; it does not publish an artifact consumed elsewhere in the graph, and it is not shown consuming another tracked repository's artifact.

## High-Level Architecture

CodeWiki is organized around one pipeline: intake, configuration, repository preparation, dependency analysis, graph construction, module clustering, agent-driven documentation generation, and delivery. CLI and web entry points converge on the same backend components.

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

Two execution surfaces sit on top of this pipeline:

- **CLI workflow** — `codewiki/cli` coordinates generation, Git branch/commit creation, progress reporting, and an optional static HTML viewer, driven by the `codewiki` console script (`codewiki.cli.main:cli`, see `pyproject.toml`).
- **Web workflow** — `codewiki/src/fe` exposes HTTP routes, job/caching models, a background worker, and template rendering for browsing generated documentation, started via `codewiki/run_web_app.py`.

Both surfaces delegate repository analysis and documentation generation to the shared backend under `codewiki/src/be`, configured through the single `Config` object defined in `codewiki/src/config.py`.

## Core Components

| Component | Path | Responsibility |
| --- | --- | --- |
| CLI Core | `codewiki/cli` | Adapts the backend generator to CLI concerns: progress stages, job state, logging, Git branch/commit workflow, and static HTML viewer creation (`CLIDocumentationGenerator`, `ConfigManager`, `GitManager`, `HTMLGenerator`). |
| CLI Models | `codewiki/cli/models` | Typed dataclasses for persistent `Configuration`/`AgentInstructions` and per-run `DocumentationJob`/`JobStatistics`/`LLMConfig`. |
| CLI Utils | `codewiki/cli/utils` | Terminal presentation: `CLILogger` for colored/leveled messages and `ProgressTracker`/`ModuleProgressBar` for weighted-stage and module-level progress. |
| Core Configuration | `codewiki/src/config.py` | The validated `Config` object: repository/output paths, provider (cluster/main/fallback) model settings, token and depth limits, agent instructions, built via `from_args`, `from_web_job`, `from_cli`, or `from_config_manager`. |
| Dependency Analysis Core | `codewiki/src/be/dependency_analyzer/analysis` | `AnalysisService`, `RepoAnalyzer`, and `CallGraphAnalyzer` coordinate repository cloning, filtered file-tree construction, and call-graph extraction. |
| Dependency Analyzers | `codewiki/src/be/dependency_analyzer/analyzers` | Per-language parsers (Python AST; Tree-sitter for JavaScript, TypeScript, Java, C#, C, C++, PHP) that emit `Node` and `CallRelationship` records. |
| Dependency Analyzer Utils | `codewiki/src/be/dependency_analyzer` (graph builder, models, utils) | `DependencyGraphBuilder`, `DependencyParser`, identifier normalization, upstream-component enrichment, persistence, and leaf-node selection. |
| Agent Orchestration | `codewiki/src/be/agent_orchestrator.py` | `AgentOrchestrator` selects complex-vs-leaf agents per module, supplies `CodeWikiDeps`, applies request limits and transient-failure retries, and safely merges `module_tree.json` changes. |
| Agent Tools | `codewiki/src/be/agent_tools` | `code_graph.py` (hub tool discovery), `deps.py` (`CodeWikiDeps` context), `str_replace_editor.py` (constrained view/create/edit/undo tool for the repository and docs workspaces). |
| Documentation Generation | `codewiki/src/be/documentation_generator.py` | Orchestrates graph loading, module ordering, leaf/parent/repository page generation, metadata, and generation statistics. |
| LLM Services | `codewiki/src/be/llm_services.py` | Builds provider clients/agent models for Anthropic and OpenAI-compatible protocols, applies stage-specific settings, tracks usage, manages fallback requests. |
| Frontend Routes and Models | `codewiki/src/fe` | `routes.py` (HTTP boundary), `models.py` (job/cache contracts), `background_worker.py` (async jobs), `cache_manager.py` (doc caching), `github_processor.py` (GitHub URL validation/cloning), `template_utils.py` (Jinja2 rendering). |
| Shared Utils | `codewiki/src/utils.py` | `FileManager`: synchronous directory creation, JSON read/write, and text-file helpers used throughout the pipeline. |

## Data Flow

The sequence below follows one documentation-generation run end to end, from either a CLI command or a web job submission, through analysis, clustering, agent-driven generation, and delivery.

```mermaid
sequenceDiagram
    participant User as CLI User or Web Caller
    participant Entry as CLI or Web Routes
    participant Config as Core Configuration
    participant Repo as Repository Checkout
    participant Analysis as Analysis Service
    participant Graph as Dependency Graph Builder
    participant Cluster as Module Clustering
    participant Orchestrator as Agent Orchestrator
    participant Tools as Agent Tools
    participant LLM as LLM Services
    participant Docs as Documentation Workspace

    User->>Entry: Submit repository path or GitHub URL
    Entry->>Config: Build Config from CLI args, web job, or ConfigManager
    Entry->>Repo: Clone or open local checkout
    Repo->>Analysis: Analyze file tree and call graph
    Analysis->>Graph: Produce components and relationships
    Graph->>Graph: Normalize IDs, resolve relationships, persist graph
    Graph->>Cluster: Select leaf nodes, build module tree
    Cluster->>Orchestrator: Process module with core component IDs
    Orchestrator->>Tools: View source, edit docs, query code graph
    Orchestrator->>LLM: Run agent with fallback models and usage limits
    LLM-->>Orchestrator: Generated content or transient failure
    alt Provider failure is transient
        Orchestrator->>Orchestrator: Restore state and retry after backoff
    else Run succeeds
        Orchestrator->>Docs: Merge module tree and write Markdown
    end
    Docs-->>Entry: Metadata, statistics, generated files
    Entry-->>User: Job result, cached page, or Git branch/commit
```

### Stage Notes

- **Intake and configuration** — `from_args` reads CLI arguments plus environment variables (`FALLBACK_MODEL`, `CLUSTER_API_KEY`, `MAIN_API_KEY`, `FALLBACK_API_KEY`); `from_web_job` reuses that path with a job-specific `docs_dir`; `from_cli` is the explicit, fully-validated constructor used once settings (models, token budgets, temperatures, API versions) are known; `from_config_manager` bridges persisted CLI settings (`~/.codewiki/config.json` plus OS keyring secrets) into `from_cli`.
- **Dependency analysis** — `AnalysisService` clones the repository when remote, builds a filtered file tree with `RepoAnalyzer`, and dispatches source files to the appropriate language analyzer in `codewiki/src/be/dependency_analyzer/analyzers`.
- **Graph construction** — `DependencyParser` and `DependencyGraphBuilder` namespace component IDs by repository, resolve call relationships, optionally enrich the graph with upstream components retrieved from the Flamingo code-graph hub, validate completeness, and persist the graph as deterministic JSON.
- **Clustering** — the backend groups leaf components into a hierarchical module tree (`module_tree.json`), optionally falling back to synthetic file-batch modules when clustering returns nothing (CLI batch size governed by the `CODEWIKI_MAX_FILES_PER_MODULE` environment variable).
- **Agent execution** — `AgentOrchestrator.process_module` decides between a complex-module agent (multi-file scope, includes the sub-module documentation tool) and a leaf-module agent, runs the agent with a 1,000-request `UsageLimits`, retries only transient provider failures (connection, rate limit, timeout, server failure, unavailability) with 60s/300s backoff, and grafts the module's result back into the shared `module_tree.json` under an `asyncio.Lock`.
- **Delivery** — the CLI can create a timestamped `docs/codewiki-YYYYMMDD-HHMMSS` branch, commit generated output, and compute a GitHub compare URL via `GitManager`; the web application caches results through `cache_manager.py` and renders them through `routes.py` and `template_utils.py`.

## Key Design Decisions

### Language-Neutral Graph Boundary
Every language analyzer (Python AST, Tree-sitter for JavaScript/TypeScript/Java/C#/C/C++/PHP) emits the same `Node` and `CallRelationship` shapes. This lets `CallGraphAnalyzer` and `DependencyGraphBuilder` aggregate, resolve, deduplicate, and cluster results without language-specific logic leaking into orchestration or documentation generation. Unresolved calls are preserved rather than discarded, so downstream consumers can treat the graph as evidence rather than a compiler-verified model.

### Complex-vs-Leaf Agent Split
`AgentOrchestrator.create_agent` classifies a module as complex (its core components span more than one file) or leaf (one file). Complex agents additionally receive the sub-module documentation tool and the full hierarchical-documentation system prompt; leaf agents receive a narrower prompt and skip child-module generation. This keeps simple modules cheap while allowing multi-file modules to decompose into structured sub-pages.

### Narrow, Explicit Retry Policy
The outer retry loop in `process_module` retries only a specific set of transient provider conditions (connection failure, rate limiting, timeout, model server failure, model unavailability), or a `FallbackExceptionGroup` where every member is one of those. Tool and filesystem failures are raised immediately instead of being silently retried, so a bug in an agent tool fails fast rather than being masked by backoff.

### Locked Graft Instead of Wholesale Tree Overwrite
Because `module_tree.json` is shared state across potentially concurrent module runs, `AgentOrchestrator` does not save an agent's possibly-stale tree snapshot directly. Instead it reloads the latest tree under an `asyncio.Lock`, grafts only the current module's path into it (`graft_module`), and saves the merged result. This preserves other modules' output even when generation overlaps.

### Idempotent Output Checks
Before invoking a model, `process_module` checks whether the expected overview or module Markdown file already exists and returns early if so. After a successful run it verifies the expected output path actually exists on disk and logs directory contents if not, rather than trusting a successful agent call alone. This makes repeated runs cheap and makes missing-output failures observable.

### Secrets Kept Out of Persisted Configuration
`ConfigManager` stores non-sensitive settings in `~/.codewiki/config.json` (version `1.0`) but stores cluster/main/fallback provider API keys in the OS keyring under the `codewiki` service name. `Config.to_dict()` excludes the three API-key fields by default (`include_secrets=True` is required for an explicit same-process transfer). This keeps credentials out of logs, caches, and version-controlled artifacts.

### Workspace Separation in the Editing Tool
`str_replace_editor` enforces that the `repo` workspace is read-only (`view` only) while the `docs` workspace supports `create`, `str_replace`, `insert`, and `undo_edit`. A leading slash on an agent-supplied path is stripped before joining to the workspace root, preventing a path from escaping the configured base directory. This keeps agents from ever mutating the source repository they are documenting.

### Optional, Non-Fatal Hub Integration
Agent Tools' code-graph integration (`code_graph.py`) reads `HUB_BASE_URL`, `WEBHOOK_SECRET`, and `GITHUB_REPOSITORY`; it requires HTTPS except for loopback hosts, and any missing configuration, failed catalog request, or hub error produces an empty tool list or a `ToolFailed` result rather than aborting generation. Dynamically discovered hub tools cannot shadow local tool names (`read_code_components`, `str_replace_editor`, `generate_sub_module_documentation`), keeping CodeWiki's own capabilities authoritative.

### Deterministic, Reproducible Graph Output
`DependencyParser` sorts component IDs and converts dependency sets to sorted lists before serialization, and name-based callee-fallback resolution iterates over sorted component IDs. This makes the persisted dependency graph and downstream documentation reproducible across runs when source input is unchanged — important for diffing generated documentation in CI or Git history.

## Related Backend Detail Pages

The reference architecture documents listed in the index provide implementation-level detail for each component summarized above, including [agent orchestration](../../reference/architecture/agent-orchestration/agent-orchestration.md), [agent tools](../../reference/architecture/agent-tools/agent-tools.md), [CLI core](../../reference/architecture/cli-core/cli-core.md), [CLI models](../../reference/architecture/cli-models/cli-models.md), [CLI utils](../../reference/architecture/cli-utils/cli-utils.md), [core configuration](../../reference/architecture/core-config/core-config.md), [dependency analysis core](../../reference/architecture/dependency-analysis-core/dependency-analysis-core.md), [dependency analyzers](../../reference/architecture/dependency-analyzers/dependency-analyzers.md), [documentation generation](../../reference/architecture/documentation-generation/documentation-generation.md), [frontend background and cache](../../reference/architecture/frontend-background-and-cache/frontend-background-and-cache.md), [frontend config](../../reference/architecture/frontend-config/frontend-config.md), [frontend GitHub processing](../../reference/architecture/frontend-github-processing/frontend-github-processing.md), [frontend models](../../reference/architecture/frontend-models/frontend-models.md), [frontend routes](../../reference/architecture/frontend-routes/frontend-routes.md), [frontend template utils](../../reference/architecture/frontend-template-utils/frontend-template-utils.md), [LLM services](../../reference/architecture/llm-services/llm-services.md), and [shared utils](../../reference/architecture/shared-utils/shared-utils.md). The full ecosystem graph is recorded in [ecosystem.md](../../reference/architecture/ecosystem.md).

For getting the system running locally, see the [development overview](../README.md), the [environment setup guide](../setup/environment.md), and the [local development guide](../setup/local-development.md). Deployment via Docker Compose (`docker/docker-compose.yml`) is covered in the [how-to for running CodeWiki with Docker Compose](../../getting-started/how-to/run-codewiki-with-docker-compose.md).
