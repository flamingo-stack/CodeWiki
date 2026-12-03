# Documentation Generation

The Documentation Generation module orchestrates the production of repository documentation from a dependency graph, clustered module tree, source components, and language-model prompts. It coordinates graph construction, module ordering, agent-based leaf-page generation, parent-overview synthesis, repository-overview generation, hierarchical file output, and metadata recording.

The implementation is centered on [`DocumentationGenerator`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/documentation_generator.py). It is an asynchronous coordinator: dependency analysis and module clustering establish the work plan, while the agent orchestrator and overview prompts turn that plan into Markdown pages.

## Purpose and Scope

Documentation Generation is responsible for:

- Building or loading a module tree for the target repository.
- Preventing oversized model prompts by grouping components and limiting child-page context.
- Generating leaf-module documentation from source components.
- Generating parent-module and repository overviews from child-page openings and module-tree structure.
- Writing documentation into a deterministic hierarchical directory layout.
- Recording generation metadata, statistics, model information, and generated files.
- Continuing independent module work when an individual module fails, while still surfacing fatal run-level errors.

It does not implement the language-specific dependency analyzers or the LLM itself. Those responsibilities belong to the dependency-analysis and LLM-service layers. Documentation Generation assembles those capabilities into one end-to-end workflow.

## Architecture Overview

```mermaid
flowchart TD
    Config["Runtime Configuration"] --> Generator["DocumentationGenerator"]
    Generator --> Graph["DependencyGraphBuilder"]
    Generator --> Cluster["Module Clustering"]
    Generator --> Tree["Module Tree Files"]
    Generator --> Orchestrator["AgentOrchestrator"]
    Generator --> Overview["Overview Prompt Generation"]
    Orchestrator --> Tools["Code Graph Tools"]
    Orchestrator --> Pages["Leaf Module Pages"]
    Overview --> ParentPages["Parent and Repository Overviews"]
    Pages --> ParentPages
    Generator --> Metadata["metadata.json"]
    ParentPages --> Output["Hierarchical Documentation Output"]
    Pages --> Output
```

### Main Collaborators

| Collaborator | Role in Documentation Generation |
| --- | --- |
| `Config` | Supplies the repository path, documentation directory, model name, maximum depth, and other runtime settings. |
| `DependencyGraphBuilder` | Produces the component map and leaf-node set used to form the module tree. |
| `cluster_modules` | Groups leaf components into an initial module hierarchy when no cached first module tree exists. |
| `AgentOrchestrator` | Generates documentation for leaf modules from their component selections and writes the resulting page. |
| `load_code_graph_tools` | Initializes code-graph tools before agent work begins. |
| `call_llm` | Generates parent-module and repository overview content from formatted overview prompts. |
| `file_manager` | Loads and saves JSON and text, creates directories, and provides filesystem access. |

## End-to-End Processing Flow

The public `run` method implements the complete workflow.

```mermaid
flowchart TD
    Start["Start run"] --> Build["Build dependency graph"]
    Build --> LoadTree{"First module tree exists?"}
    LoadTree -->|"Yes"| ReadTree["Load cached first module tree"]
    LoadTree -->|"No"| Cluster["Cluster leaf nodes into modules"]
    Cluster --> SaveFirst["Save first module tree"]
    ReadTree --> EmptyCheck{"Tree empty with leaf nodes?"}
    SaveFirst --> EmptyCheck
    EmptyCheck -->|"Yes"| Synthetic["Create directory-based synthetic modules"]
    EmptyCheck -->|"No"| SaveTree["Save active module tree"]
    Synthetic --> SaveTree
    SaveTree --> Generate["Generate module documentation"]
    Generate --> Metadata["Create metadata.json"]
    Metadata --> Finish["Complete run"]
```

### Dependency Graph Preparation

`run` begins with `DependencyGraphBuilder.build_dependency_graph()`. The result contains:

- `components`: a mapping from component identity to component metadata, including the source file's relative path.
- `leaf_nodes`: the components selected as leaves for documentation grouping and processing.

The generator creates the documentation directory before reading or writing module-tree files. The active tree is stored in `module_tree.json`, while the initially clustered or cached tree is stored in `first_module_tree.json`.

### Module Clustering and Synthetic Modules

If `first_module_tree.json` is absent, `cluster_modules` groups leaf nodes using the component map and configuration. The result is cached so later runs can reuse the initial organization.

A synthetic-module fallback handles the case where the tree is empty even though leaf nodes exist. This protects the generation process from falling back to a single oversized repository prompt. Components are grouped by the first directory segment of their relative path, with names normalized by replacing periods with hyphens and lowercasing them. Components without a usable mapping are placed in a `misc` group.

Each synthetic module contains a name, component list, leaf-node list, and empty child mapping, making it compatible with normal tree traversal.

## Module Processing Strategy

### Leaf-First Ordering

`get_processing_order` performs a post-order traversal of the module tree. Children are added before their parent, so leaf pages are available before an overview prompt needs to summarize them.

```mermaid
flowchart LR
    LeafA["Leaf Module A"] --> Parent["Parent Module"]
    LeafB["Leaf Module B"] --> Parent
    Parent --> Repository["Repository Overview"]
```

`is_leaf_module` identifies a leaf by checking whether its `children` mapping is absent or empty. For a non-empty tree, the generator processes modules in waves grouped by tree height. All modules at one height are eligible for concurrent processing after the lower levels have completed. A semaphore limits the number of active tasks.

The concurrency limit is controlled by the `CODEWIKI_CONCURRENCY` environment variable and defaults to `6`. This balances throughput against model, filesystem, and process pressure.

### Processing a Leaf Module

For each leaf module, the generator:

1. Resolves the module information from the active tree.
2. Reads the module's component names.
3. Logs component and source-file statistics.
4. Creates the full nested output directory for the module.
5. Calls `AgentOrchestrator.process_module` with the module name, component map, selected component names, module path, and output directory.
6. Records the module as processed after successful completion.

The agent orchestrator is responsible for the detailed source-aware page generation. Documentation Generation supplies the scope and destination rather than duplicating that agent behavior.

### Processing a Parent Module

For a parent module, the generator:

1. Creates the module's nested output directory.
2. Calls `generate_parent_module_docs`.
3. Builds a compact overview structure containing the module tree and available child-page openings.
4. Formats either a module-overview prompt or repository-overview prompt.
5. Calls the configured LLM off the event loop.
6. Extracts content from `<OVERVIEW>` markers when present.
7. Falls back to the complete LLM response when markers are missing.
8. Saves the result as the parent page or `overview.md` for the repository root.

A failed individual module is logged with its traceback and does not prevent other modules in the same run from proceeding. A failure in the outer `run` workflow is logged and re-raised.

## Parent and Repository Overview Generation

Parent overviews are intentionally generated after their children. `build_overview_structure` creates a prompt-oriented representation of the tree:

- Component lists are replaced with `component_count` values.
- The target module is marked with `is_target_for_overview_generation`.
- Direct child documentation is loaded from each child's page.
- Only the opening portion of each child page is included.

`page_opening` limits each child excerpt to `OVERVIEW_CHILD_PAGE_CHARS`, which defaults to `2000`. It prefers to cut at a paragraph boundary and appends a continuation notice when truncation occurs. The limit can be overridden through the `CODEWIKI_OVERVIEW_CHILD_PAGE_CHARS` environment variable.

This approach gives an overview model the module shape and enough context to describe each child without injecting every complete child page into the prompt.

```mermaid
sequenceDiagram
    participant Generator as DocumentationGenerator
    participant Files as Documentation Files
    participant Prompt as Overview Prompt Formatter
    participant Model as LLM Service

    Generator->>Files: Load module_tree.json
    Generator->>Files: Read direct child page openings
    Generator->>Generator: Count components and mark target module
    Generator->>Prompt: Format module or repository overview prompt
    Prompt-->>Generator: Rendered prompt
    Generator->>Model: Generate overview off event loop
    Model-->>Generator: Overview response
    Generator->>Generator: Extract OVERVIEW content when present
    Generator->>Files: Save overview page
```

### Existing-File Checks

Before generating an overview, `generate_parent_module_docs` checks for:

- An existing `overview.md` in the target directory.
- An existing module-named Markdown file in that directory.

If either exists, the method returns the loaded module tree without overwriting the page. This supports restartability and protects previously generated documentation.

## Output Layout

The generator always creates a directory for a named module, including root-level modules. For a base documentation directory named `docs`, a hierarchy conceptually looks like this:

```text
docs/
├── first_module_tree.json
├── module_tree.json
├── overview.md
├── metadata.json
└── module_name/
    ├── module_name.md
    └── child_name/
        └── child_name.md
```

`_get_nested_working_dir` joins the base directory with every element of `module_path`. An empty path represents the repository overview and remains at the base directory. This convention makes each module's page and its descendants easy to locate and keeps parent-page child references predictable.

For a small repository with an empty module tree, the generator uses a single-pass path. It asks the agent orchestrator to process the entire repository, saves the resulting tree, and renames the generated repository-named Markdown file to `overview.md`.

## Metadata and Operational Records

After page generation, `create_documentation_metadata` writes `metadata.json`. It records:

- Generation timestamp.
- Main model name.
- Generator version, currently `1.0.1`.
- Repository path and optional commit identifier.
- Total component count.
- Leaf-node count.
- Configured maximum depth.
- Standard files such as `overview.md`, `module_tree.json`, and `first_module_tree.json`.
- All discovered Markdown files below the documentation directory, stored as paths relative to that directory.

The recursive Markdown scan means metadata reflects hierarchical pages rather than only files at the root.

## Configuration and Environment Controls

| Setting | Effect | Default or source |
| --- | --- | --- |
| `config.docs_dir` | Base output directory for trees, pages, and metadata. | Supplied by `Config`. |
| `config.repo_path` | Repository being analyzed and fallback name for the repository overview. | Supplied by `Config`. |
| `config.main_model` | Model used for parent and repository overview generation and recorded in metadata. | Supplied by `Config`. |
| `config.max_depth` | Maximum depth recorded in metadata and used by surrounding configuration. | Supplied by `Config`. |
| `CODEWIKI_CONCURRENCY` | Maximum number of concurrent module-processing tasks. | `6`. |
| `CODEWIKI_OVERVIEW_CHILD_PAGE_CHARS` | Maximum child-page opening included in an overview prompt. | `2000`. |
| `commit_id` | Optional source revision recorded in metadata. | Constructor argument, default `None`. |

## State and Data Contracts

### Module Tree

The generator expects module-tree entries to provide a component list and a child mapping. A typical logical entry contains:

- `name`: display or storage name for the module.
- `components`: component identities assigned to the module.
- `leaf_nodes`: optional leaf-node information used by upstream clustering.
- `children`: nested module entries, or an empty mapping for a leaf.

The active tree is loaded from `module_tree.json` during page generation. The first tree controls processing order and is loaded from `first_module_tree.json`.

### Component Map

The component map is consumed for source-file statistics and passed to the agent orchestrator. Components are expected to expose a `relative_path` attribute. The generator does not interpret language-specific syntax itself.

### Generated Content

Leaf pages come from `AgentOrchestrator.process_module`. Parent pages come from `call_llm` and may be wrapped in `<OVERVIEW>` markers. The parser removes those markers when both are present and otherwise preserves the complete response.

## Failure Handling and Restartability

The module uses several resilience mechanisms:

- Cached module trees avoid repeating clustering work.
- Synthetic modules avoid an oversized whole-repository prompt.
- Existing overview files are not regenerated.
- A semaphore bounds concurrent work.
- Module failures are isolated and logged with tracebacks.
- Metadata generation tolerates failures while listing Markdown files and logs a warning.
- The outer `run` method re-raises fatal failures so callers can mark the job unsuccessful.

A partially generated output directory can therefore be inspected or resumed, although missing pages may still require a subsequent run to regenerate them.

## Performance Considerations

The design uses dynamic programming over the module hierarchy: child results are materialized once and then summarized by parents. The main performance controls are:

1. **Wave-based concurrency**: independent modules at the same height run concurrently.
2. **Bounded task count**: `CODEWIKI_CONCURRENCY` prevents unlimited model calls.
3. **Compact overview prompts**: component lists become counts and child pages are truncated to openings.
4. **Cached clustering**: the first module tree is reused when available.
5. **Off-loop model calls**: parent overview calls run through `asyncio.to_thread`, preventing synchronous LLM work from blocking the event loop.

The trade-off is that parent pages cannot start until their child wave has completed, because their prompts depend on child documentation.

## Component Interaction Summary

```mermaid
flowchart TD
    Run["run()"] --> Analyzer["DependencyGraphBuilder"]
    Analyzer --> Components["Component Map"]
    Analyzer --> Leaves["Leaf Nodes"]
    Components --> Clusterer["cluster_modules"]
    Leaves --> Clusterer
    Clusterer --> ModuleTree["module_tree.json"]
    ModuleTree --> Order["Leaf-first processing order"]
    Order --> LeafWork["AgentOrchestrator.process_module"]
    LeafWork --> LeafDocs["Leaf Markdown pages"]
    LeafDocs --> Structure["build_overview_structure"]
    ModuleTree --> Structure
    Structure --> Prompt["Formatted overview prompt"]
    Prompt --> LLM["call_llm"]
    LLM --> ParentDocs["Parent and repository pages"]
    LeafDocs --> Metadata["create_documentation_metadata"]
    ParentDocs --> Metadata
```

## Practical Extension Points

When extending Documentation Generation, preserve these boundaries:

- Keep language-specific analysis in the dependency-analysis layer.
- Keep source-aware leaf-page generation in `AgentOrchestrator` and its tools.
- Keep overview prompt construction in the prompt-template layer.
- Preserve the module-tree schema so cached trees remain readable.
- Preserve the nested path convention because overview discovery depends on it.
- Use bounded asynchronous work for new per-module operations.
- Add any newly generated files to metadata discovery or the standard file list as appropriate.
- Avoid passing complete child pages into overview prompts unless the context budget is explicitly reconsidered.

## Summary

Documentation Generation is the orchestration layer that turns repository structure into a navigable documentation tree. It builds the analysis inputs, creates a safe module hierarchy, generates detailed leaf pages first, synthesizes parent and repository overviews from compact child context, and records the resulting artifact set. Its leaf-first scheduling, bounded concurrency, prompt-size controls, cached state, and graceful per-module failure handling are the central design decisions that make large-repository documentation generation practical.
