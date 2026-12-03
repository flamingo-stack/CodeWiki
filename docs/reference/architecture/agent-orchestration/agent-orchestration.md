# Agent Orchestration

Agent Orchestration coordinates the per-module documentation pipeline. It selects an AI agent configuration from module complexity, supplies the agent with repository and documentation context, runs the agent with fallback models and usage limits, retries transient provider failures, and merges the resulting module-tree changes safely when multiple modules are processed concurrently.

The implementation is centered on `AgentOrchestrator` in [`codewiki/src/be/agent_orchestrator.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/agent_orchestrator.py). It is a backend coordination layer rather than a documentation renderer: the agent tools perform code inspection and file editing, while Agent Orchestration controls when and with what context those tools run.

## Responsibilities

Agent Orchestration is responsible for:

- Building an orchestrator from a validated `Config` instance.
- Creating either a complex-module agent or a leaf-module agent.
- Attaching the appropriate code-reading, editing, sub-module, and code-graph tools.
- Constructing `CodeWikiDeps`, the per-run dependency object shared by agent tools.
- Loading the repository-wide module tree from the base documentation directory.
- Skipping work when the overview or module documentation already exists.
- Formatting the user prompt with the module name, component identifiers, component metadata, and current module tree.
- Applying a request limit to each agent run and recording model usage.
- Retrying only failures that indicate a transient model-provider problem.
- Re-reading and locking the module tree before grafting the current module's changes back into it.
- Verifying that the expected module documentation file was written.

It does not discover the dependency graph, define the prompt templates, implement individual agent tools, or expose HTTP or CLI routes. Those concerns are supplied by neighboring backend and interface layers.

## Architecture Overview

The orchestration boundary receives a module description and a configured repository workspace. It then assembles an agent around shared dependencies and tools.

```mermaid
flowchart LR
    Caller["CLI or Web Caller"] --> Orchestrator["AgentOrchestrator"]
    Config["Config"] --> Orchestrator
    Orchestrator --> Complexity["Complexity Decision"]
    Complexity --> ComplexAgent["Complex Module Agent"]
    Complexity --> LeafAgent["Leaf Module Agent"]
    ComplexAgent --> Tools["Agent Tools"]
    LeafAgent --> Tools
    Tools --> Source["Repository Source"]
    Tools --> Docs["Generated Documentation"]
    Orchestrator --> Tree["module_tree.json"]
```

### Runtime Collaborators

| Collaborator | Role in the orchestration flow |
| --- | --- |
| `Config` | Supplies repository and documentation paths, model settings, maximum depth, and optional agent instructions. |
| `CodeWikiDeps` | Carries the current module, component map, module path, module tree, configuration, and tool state into the agent run. |
| `Agent` from `pydantic_ai` | Executes the documentation task and invokes the registered tools. |
| Fallback model collection | Provides model failover for requests made during a run. |
| Prompt formatters | Produce system prompts for complex and leaf modules and the per-run user prompt. |
| Agent tools | Read code, edit files, generate child documentation when applicable, and query the code graph. |
| `FileManager` | Loads and saves the shared module-tree JSON file and supports file existence checks around generated output. |
| Usage tracking | Records the request activity for the module run. |

## Agent Selection

`create_agent` calls `is_complex_module`. That decision is based on the number of distinct source files represented by the module's core component identifiers:

- A module is **complex** when its core components span more than one file.
- A module is a **leaf** when its core components resolve to one file or when no more than one distinct file is represented.

Both agent types use the configured fallback model collection, `CodeWikiDeps`, the code-reading tool, the editing tool, and code-graph tools. Complex agents additionally receive the sub-module documentation tool and the full system prompt. Leaf agents receive the leaf system prompt and do not receive the sub-module generation tool.

Every created agent is configured with three SDK-level retries. This is separate from Agent Orchestration's outer retry loop: SDK retries handle failures inside an agent request, while the outer loop can restart the entire module run after a qualifying provider failure.

```mermaid
flowchart TD
    Start["Module Components"] --> Files["Collect Distinct Component Files"]
    Files --> Decision{{"More Than One File?"}}
    Decision -->|"Yes"| Complex["Create Complex Agent"]
    Decision -->|"No"| Leaf["Create Leaf Agent"]
    Complex --> ChildTool["Include Sub-Module Tool"]
    Leaf --> NoChildTool["Omit Sub-Module Tool"]
    ChildTool --> Run["Run Documentation Agent"]
    NoChildTool --> Run
```

## Per-Module Processing

`process_module` is the main execution path. Its inputs are:

- `module_name`: the display and output name used for the current module.
- `components`: a mapping from component identifiers to dependency-analysis nodes.
- `core_component_ids`: the components that define the module's scope.
- `module_path`: the module's location in the hierarchical module tree. An empty path represents the repository root.
- `working_dir`: the directory in which the current module's documentation is written.

The method logs the scope, resets the request counter for the module, and loads `module_tree.json` from `config.docs_dir`. The tree is deliberately loaded from the base documentation directory even when `working_dir` is nested, so every module participates in the same hierarchy.

It then creates `CodeWikiDeps` with the following important state:

- Absolute repository and documentation paths.
- The current component map and module name.
- The current module path and tree snapshot.
- Configured maximum depth and the current depth.
- The active configuration and combined custom instructions.
- A registry for tool-managed state.
- A set of completed sub-modules used to avoid repeating completed child work after a retry.

Before invoking the model, the method checks for existing output. An existing overview file causes the method to return the current tree. An existing module file also causes an early return. This makes repeated runs idempotent for already-produced pages and avoids unnecessary model requests.

## Prompt And Tool Context

For a new module run, the user prompt is built from the module name, core component identifiers, component metadata, and the module tree held by the dependency object. The system prompt is selected during agent creation:

- Complex modules receive instructions appropriate for hierarchical documentation and may create sub-module pages.
- Leaf modules receive instructions for documenting a single module without decomposing it.
- Optional instructions from `Config.get_prompt_addition()` are appended to either prompt family.

The agent can inspect source components, edit the documentation workspace, and use code-graph capabilities. The orchestrator does not interpret the generated Markdown itself. It treats successful agent completion as a signal to merge state, then checks that the expected output path exists.

## Request Limits And Model Failures

Each module run is passed a `UsageLimits` value with a request limit of 1,000. The configured fallback models are also wrapped by the model service so requests can be counted and logged during execution.

The outer retry policy is intentionally narrow. A failure is retryable only when it is one of the following provider conditions:

- Connection failure.
- Rate limiting.
- Request timeout.
- Model server failure.
- Model unavailability.

A `FallbackExceptionGroup` is retryable only when every exception in the group is one of those transient model errors. Other exceptions, including tool and filesystem failures, are raised immediately rather than being delayed and replayed.

The retry schedule allows two delayed retries after the initial attempt, with waits of 60 seconds and 300 seconds. Before each retry, the orchestrator restores the dependency state captured at the start of the first attempt. Completed child modules remain tracked so a child that finished during a failed parent attempt is not written or charged for again.

```mermaid
sequenceDiagram
    participant Caller as Caller
    participant AO as Agent Orchestrator
    participant Model as Fallback Model Set
    participant Tools as Agent Tools
    participant FS as Documentation Files
    Caller->>AO: process module
    AO->>FS: Load module tree
    AO->>Model: Run agent with request limit
    Model->>Tools: Invoke code and editing tools
    Tools->>FS: Read source and write documentation
    alt Provider failure is transient
        AO->>AO: Restore run state
        AO->>Model: Retry after backoff
    else Run succeeds
        AO->>FS: Merge module tree changes
    end
    AO-->>Caller: Return updated tree
```

## Concurrent Module-Tree Updates

The module tree is shared state. Multiple module pages can be generated at the same time, and each agent starts with a tree snapshot that may become stale while it runs. Saving that stale snapshot wholesale would erase changes made by another page.

Agent Orchestration avoids that race in two steps:

1. `_tree_lock()` returns one `asyncio.Lock` for the currently running event loop.
2. After the agent finishes, `process_module` acquires the lock, reloads the latest tree from disk, grafts only the current module path from the dependency tree, and saves the merged result.

`graft_module` preserves unrelated modules in the latest tree. For a non-empty module path, it walks the corresponding `children` dictionaries and replaces only the selected module entry. For an empty module path, it replaces the complete tree because the root run owns the repository-wide result.

```mermaid
flowchart TD
    AgentState["Agent's Tree Snapshot"] --> Lock["Acquire Event-Loop Tree Lock"]
    Latest["Reload Latest module_tree.json"] --> Merge["Graft Current Module"]
    AgentState --> Merge
    Merge --> Save["Save Merged Tree"]
    Save --> Release["Release Lock"]
    Latest --> Merge
```

This design gives each run an isolated working snapshot while making the final persistence operation narrow and serialized. It also explains why the tree is re-read after the model call rather than saved directly from `deps.module_tree`.

## Output Layout And Idempotency

The caller supplies a `working_dir` that already represents the current module's hierarchical directory. The expected module page is therefore:

```text
docs/<module-path>/<module-name>/<module-name>.md
```

The overview file is expected directly in `working_dir`. The shared module tree is instead stored at the base documentation directory as `module_tree.json`.

On success, the method logs the expected output and checks the filesystem. If the agent reports success but the expected Markdown file is absent, the method logs the directory contents and does not silently treat the missing page as valid. The method still returns the merged tree because the agent call itself completed, so callers should use the log signal and filesystem verification when diagnosing incomplete output.

The early existence checks provide practical idempotency:

- Existing overview documentation prevents the module from being processed again.
- Existing module documentation prevents duplicate generation.
- A retry restores orchestration state without discarding already-finished child work.

## State And Error Boundaries

There are three notable state boundaries:

1. **Configuration state** is read from `Config` and remains stable for the orchestrator lifetime.
2. **Run state** is held in `CodeWikiDeps` and is specific to one module invocation.
3. **Repository state** is persisted in generated files and `module_tree.json`.

Exceptions from agent execution are logged with the module name and full traceback, then re-raised unless they satisfy the transient-provider retry policy. Filesystem failures while loading or saving the tree are not classified as model failures and therefore are not retried by the outer loop.

## Operational Considerations

- Supply valid model configuration and provider credentials through `Config`; the orchestrator delegates provider construction to the LLM service layer.
- Ensure the base documentation directory exists and is writable before starting module processing.
- Treat `module_tree.json` as shared state when parallelizing work. The built-in lock protects concurrent runs in the same event loop, while separate processes would require an external coordination mechanism.
- Keep module paths consistent with the hierarchy used by the documentation generator. A mismatched path can cause a valid page to be grafted into the wrong tree location.
- Monitor request usage because one module can consume up to 1,000 requests before the SDK limit stops the run, in addition to model-provider retries.
- Investigate a missing output file even when the agent call returns successfully; the post-run verification is specifically intended to surface that condition.

## Extension Points

The orchestration design can be extended without changing the persistence protocol:

- Add a new agent tool to the appropriate agent construction branch.
- Change complexity classification by updating the module-complexity utility.
- Add prompt behavior through the prompt formatters or `Config` agent instructions.
- Change provider failover behavior in the fallback-model service while preserving the `Agent` interface.
- Adjust transient retry classes or delays when provider behavior changes.
- Add a different persistence backend by replacing the `FileManager` tree load/save operations and preserving the locked read-modify-write semantics.

The most important invariant for extensions is that an agent run may modify only its own module branch during final tree persistence. That invariant prevents parallel documentation jobs from deleting one another's hierarchy entries.

## Summary

Agent Orchestration is the execution and consistency layer for generated documentation. It turns a module description into a purpose-built AI agent, equips that agent with repository-aware dependencies and tools, bounds and retries provider calls, and safely persists both documentation pages and module-tree metadata. Its complex-versus-leaf split keeps simple modules inexpensive while allowing multi-file modules to decompose into structured documentation, and its locked graft operation preserves correctness when module generation overlaps.
