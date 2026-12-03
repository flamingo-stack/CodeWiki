# Agent Tools

The Agent Tools module provides the runtime capabilities that documentation-writing agents use to inspect repository code, access cross-repository code intelligence, carry shared generation state, and create or revise documentation. It is the boundary between the agent orchestration layer and the local repository and documentation workspaces.

The module is implemented by three cooperating areas:

- **Code Graph Integration** discovers tools exposed by the Flamingo hub and presents them to the agent as typed asynchronous tools.
- **Dependency Context** packages paths, module position, configuration, component metadata, and retry state into `CodeWikiDeps`.
- **Documentation Editing** implements the `str_replace_editor` tool and its lower-level file, viewport, history, and validation helpers.

The source is in [`code_graph.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/code_graph.py), [`deps.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/deps.py), and [`str_replace_editor.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_tools/str_replace_editor.py).

## Role in the System

The Agent Tools module is invoked by the agent orchestration and documentation-generation flows. The orchestrator supplies a `RunContext[CodeWikiDeps]` to tools, while the tools use that context to constrain file access and preserve state across calls. Local repository files are read through the editor in read-only mode; generated documentation is created or changed in the separate documentation workspace.

The module also supports code that is not present in the local checkout. When the hub environment is configured, the code-graph integration retrieves the repository-specific tool catalog, converts each valid description into a Pydantic AI tool, and forwards calls to the hub. If that integration is unavailable, the agent continues with local tools only.

## Architecture Overview

```mermaid
flowchart LR
    Orchestrator["Agent Orchestrator"] --> Context["CodeWikiDeps"]
    Context --> Editor["str_replace_editor"]
    Context --> Graph["Code Graph Tools"]
    Editor --> Repo["Repository Workspace"]
    Editor --> Docs["Documentation Workspace"]
    Editor --> Mermaid["Mermaid Validator"]
    Graph --> Hub["Flamingo Code Graph Hub"]
    Hub --> External["Cross Repository Definitions"]
```

## Tool Lifecycle

Tool setup occurs before agents are built. Code-graph tools are loaded once in a worker thread, avoiding synchronous network work inside the asynchronous agent loop. The editor is instantiated per call with the registry and documentation path from the current dependency context, while the registry retains edit history and Mermaid-validation attempt counters.

```mermaid
sequenceDiagram
    participant Pipeline as "Generation Pipeline"
    participant Loader as "Code Graph Loader"
    participant Hub as "Flamingo Hub"
    participant Agent as "Documentation Agent"
    participant Editor as "Editor Tool"

    Pipeline->>Loader: Load tool catalog once
    Loader->>Hub: GET tools with repository identity
    Hub-->>Loader: Tool names, descriptions, schemas
    Loader-->>Pipeline: Cached local and hub tools
    Pipeline->>Agent: Build agent with CodeWikiDeps
    Agent->>Editor: View or edit workspace
    Editor-->>Agent: Numbered content or edit result
    Agent->>Hub: Invoke a discovered graph tool
    Hub-->>Agent: Fenced data result or failure
```

## Code Graph Integration

The code-graph integration is implemented by `HubSettings` and the surrounding functions in `code_graph.py`.

### Hub Configuration

`read_hub_settings()` reads `HUB_BASE_URL`, `WEBHOOK_SECRET`, and `GITHUB_REPOSITORY` from the environment. All three values are required. The hub URL must use HTTPS, except that HTTP is accepted for loopback hosts (`localhost` and `127.0.0.1`). Invalid or incomplete configuration disables graph tools rather than interrupting documentation generation.

`HubSettings` normalizes the base URL and derives a single tools endpoint:

```text
{HUB_BASE_URL}/api/ci/code-documentation/tools
```

It also supplies the Bearer authorization and JSON `Accept` headers used for both catalog and tool requests.

### Dynamic Tool Discovery

`_fetch_tools()` performs a bounded synchronous catalog request using the repository identity. Each valid catalog entry must contain a non-empty name and an input JSON schema. The entry is converted by `_make_tool()` into a Pydantic AI `Tool` whose callable sends the original arguments to the hub.

The catalog is deliberately dynamic because the available tools can differ for public and private repositories. Local tool names are protected: a hub entry named `read_code_components`, `str_replace_editor`, or `generate_sub_module_documentation` is skipped so remote data cannot replace CodeWiki’s own capabilities.

### Caching and Failure Behavior

`code_graph_tools()` caches the catalog for the process. `load_code_graph_tools()` calls it in a worker thread, and `reset_code_graph_tools_cache()` exists for tests and controlled reinitialization.

Failures are non-fatal and explicit:

- Missing configuration or an insecure URL disables the integration.
- A failed catalog request produces an empty tool list.
- Request timeouts, HTTP errors, invalid JSON, missing content, and hub error responses become `ToolFailed` results for the affected tool.
- Successful responses must contain a string `content` field.

This design lets an agent continue with repository-local evidence when the hub is unavailable while preserving a useful failure message in the agent transcript.

## Dependency Context

`CodeWikiDeps` is a dataclass that carries the shared state required by agent tools. Its fields establish both the scope of the current run and the location where output may be written.

| Field | Purpose |
| --- | --- |
| `absolute_docs_path` | Absolute root of the generated documentation workspace. |
| `absolute_repo_path` | Absolute root of the repository being documented. |
| `registry` | Mutable run registry used for edit history and validation counters. |
| `components` | Component name to dependency-analyzer `Node` mapping. |
| `path_to_current_module` | Module-tree path for the active documentation task. |
| `current_module_name` | Display-independent identifier of the active module. |
| `module_tree` | Full module structure available to the agent. |
| `max_depth` and `current_depth` | Bounds and position for recursive documentation generation. |
| `config` | Global CodeWiki configuration, including LLM settings. |
| `custom_instructions` | Optional caller-provided instructions. |
| `finished_sub_modules` | Paths of submodules already completed, preventing duplicate work after retryable provider errors. |

The dependency object is intentionally a context carrier rather than a service locator. The editor reads paths and registry state from it, and the typed tool signature makes that requirement visible to Pydantic AI.

## Documentation Editing

The public `str_replace_editor` function exposes a constrained filesystem interface with five commands:

| Command | Behavior |
| --- | --- |
| `view` | Displays a numbered file or lists non-hidden directory entries up to two levels deep. |
| `create` | Creates a new file and its missing parent directories. Existing files cannot be overwritten with this command. |
| `str_replace` | Replaces one unique text occurrence and records the previous content for undo. |
| `insert` | Inserts text at a zero-based line position and records the previous content. |
| `undo_edit` | Restores the most recent stored version for the target path. |

The `working_dir` argument is either `repo` or `docs`. Repository access is read-only: only `view` is permitted there. Documentation access supports creation and editing. A leading slash is stripped before the selected workspace root is joined to the requested path, preventing an agent-provided path from discarding the configured base directory.

### EditTool

`EditTool` performs command dispatch, path validation, file I/O, history management, output formatting, and edit logging. It rejects relative paths after workspace resolution, missing targets for non-creation commands, creation of an existing file, and non-view operations on directories.

Read operations try multiple encodings, including UTF-8 and Latin-1 fallback. Output is formatted like `cat -n` and is capped at 16,000 characters using `maybe_truncate()`. The truncation marker tells the agent to request a narrower range rather than assuming the omitted content is absent.

Replacement edits must match exactly once. Zero matches and multiple matches are reported without changing the file. Successful replacements and insertions save the previous text in the registry-backed file history, allowing `undo_edit` to restore it.

### Filemap and WindowExpander

`Filemap` uses Tree-sitter to produce a compact view of large Python files by eliding sufficiently long function bodies. It is an optional fallback controlled by module constants and is currently disabled by default.

`WindowExpander` can widen a requested line range toward blank lines, Python declarations, decorators, and file boundaries. The current expansion limits are zero, so the behavior is available without silently enlarging responses. Its algorithm remains useful for callers that enable expansion in a future configuration.

### Validation and Observability

Python edits can optionally run a focused Flake8 check for syntax and selected structural errors. When enabled, previous errors are adjusted across the replacement window so the response emphasizes newly introduced problems.

Markdown edits trigger `validate_mermaid_diagrams()`. The registry tracks attempts per file and stops after three failed validation attempts to avoid an infinite repair loop. Successful validation resets the counter. Every operation also appends human-readable messages to the tool log and emits operational details through the module logger.

## Request and Edit Safety

The main safety boundaries are:

1. **Workspace separation:** repository files are view-only, while generated files are edited under the documentation root.
2. **Path validation:** command and path combinations are checked before file access.
3. **Unique replacement:** ambiguous text replacements are refused instead of guessing.
4. **Bounded output:** large responses are truncated with an instruction to narrow the view.
5. **Secure hub transport:** non-loopback hub calls require HTTPS and use a Bearer secret.
6. **Tool-name isolation:** dynamically discovered hub tools cannot shadow local CodeWiki tools.
7. **Failure containment:** hub and validation failures are returned as tool results or warnings, allowing the overall generation run to proceed when possible.

## Operational Summary

A normal run follows this pattern:

1. The pipeline constructs `CodeWikiDeps` with repository and documentation roots, module metadata, configuration, and a mutable registry.
2. The pipeline loads the dynamic code-graph catalog once, if secure hub settings are available.
3. The agent views local source files through the `repo` workspace and uses graph tools for definitions outside the checkout.
4. The agent creates or edits Markdown under the `docs` workspace.
5. The editor records changes, validates Mermaid diagrams in Markdown, and returns bounded numbered output.
6. A retry can reuse `finished_sub_modules` and undo history without repeating completed work.

The Agent Tools module therefore combines local deterministic editing with optional remote code intelligence while keeping workspace boundaries, tool schemas, and recoverable state explicit.