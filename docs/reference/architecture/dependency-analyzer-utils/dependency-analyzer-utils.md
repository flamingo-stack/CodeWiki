# Dependency Analyzer Utils

The Dependency Analyzer Utils module provides the data contracts and assembly pipeline that turn a repository's source code into a validated, persisted dependency graph. It coordinates AST and call-graph analysis, converts analyzer output into namespaced `Node` records, incorporates managed upstream components when the hub is available, and selects graph leaves for downstream documentation generation.

The module is primarily an integration boundary. Language-specific extraction belongs to the dependency analyzers, while higher-level traversal and repository analysis are supplied by the dependency-analysis-core and agent-orchestration areas. Dependency Analyzer Utils gives those stages a stable graph model, deterministic identifiers, persistence format, and graceful behavior when upstream data is unavailable.

## Responsibilities

- Construct a repository-wide component graph from structural and call-graph analysis.
- Normalize component identifiers into repository-namespaced fully qualified IDs.
- Represent components, call relationships, repositories, analysis results, and partial selections with Pydantic models.
- Resolve local dependency relationships and preserve only relationships whose targets can be mapped to components.
- Retrieve source-backed components from the managed code graph for upstream repositories.
- Link local components to the upstream components they import.
- Persist a deterministic JSON dependency graph for later traversal and documentation work.
- Validate graph completeness and filter leaf nodes to useful documentation entry points.
- Continue with local-only analysis when hub configuration or upstream requests are unavailable.

## Architecture Overview

```mermaid
flowchart TD
    Config["Repository Configuration"] --> Builder["Dependency Graph Builder"]
    Builder --> Parser["Dependency Parser"]
    Parser --> Analysis["Analysis Service"]
    Analysis --> Analyzers["Language Analyzers"]
    Analyzers --> CallData["Functions and Relationships"]
    CallData --> Models["Node and Relationship Models"]
    Models --> Upstream["Upstream Component Loader"]
    Upstream --> Graph["Combined Component Graph"]
    Graph --> Validation["Graph Completeness Validation"]
    Validation --> Leaves["Filtered Leaf Nodes"]
    Graph --> Persist["Deterministic JSON Graph"]
    Leaves --> Documentation["Documentation Pipeline"]
```

## Processing Lifecycle

A normal build is orchestrated by `DependencyGraphBuilder.build_dependency_graph()`:

1. The configured dependency-graph directory is created.
2. The repository name is sanitized and used to derive graph and filtered-folder output paths.
3. Include and exclude patterns are passed to `DependencyParser`.
4. The parser asks `AnalysisService` to analyze file structure and build a call graph.
5. Function and class records are converted into `Node` objects with repository-scoped IDs.
6. Relationship records are mapped to local component IDs and added to each caller's `depends_on` set.
7. Upstream components are loaded from the hub when configured, and local import edges are augmented.
8. The combined components are serialized to JSON.
9. A traversal graph is built and checked for completeness.
10. Leaf nodes are filtered by identifier validity, component type, and component availability.
11. The component dictionary and retained leaf-node IDs are returned to downstream consumers.

```mermaid
sequenceDiagram
    participant Builder as "Graph Builder"
    participant Parser as "Dependency Parser"
    participant Service as "Analysis Service"
    participant Hub as "Code Graph Hub"
    participant Validator as "Graph Validation"
    participant Consumer as "Documentation Consumer"

    Builder->>Parser: Parse repository with file patterns
    Parser->>Service: Analyze structure and call graph
    Service-->>Parser: Functions and relationships
    Parser-->>Builder: Local component nodes
    Builder->>Hub: Load upstream components and imports
    Hub-->>Builder: Upstream nodes or unavailable result
    Builder->>Validator: Validate combined graph
    Validator-->>Builder: Validated traversal graph
    Builder-->>Consumer: Components and filtered leaves
```

## Component Areas

### Parsing and Local Graph Construction

`DependencyParser` is the local extraction boundary. It stores the absolute repository path, optional include and exclude patterns, a component map, and the set of discovered modules. Its `parse_repository()` method performs three stages:

- File-structure analysis through `AnalysisService._analyze_structure()`.
- Call-graph analysis through `AnalysisService._analyze_call_graph()`.
- Component and relationship conversion through `_build_components_from_analysis()`.

Each analyzer-produced ID is prefixed with the repository directory name. The resulting format is effectively `repository.module.path::ComponentName`, allowing components from different repositories to coexist without identifier collisions. The original analyzer ID, namespaced ID, and legacy file/name form are all temporarily mapped during relationship resolution.

When a relationship's callee cannot be resolved by ID, the parser performs a deterministic name-based fallback over sorted components. Only relationships with a resolved caller and a mapped callee are added to `depends_on`; unresolved external references do not create fabricated local nodes.

Source: [Dependency Parser](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/ast_parser.py)

### Graph Assembly and Leaf Selection

`DependencyGraphBuilder` is the orchestration boundary around parsing, enrichment, persistence, validation, and leaf selection. It derives an output file named after the sanitized repository directory, such as `repository_name_dependency_graph.json`, under the configured dependency graph directory.

The builder incorporates components returned by `load_upstream_components()`. It then constructs a traversal graph with the dependency-analysis core's graph utilities, validates that graph against the component collection, and obtains leaf nodes. Leaf filtering follows these rules:

- Empty identifiers and identifiers containing parsing-error terms are rejected.
- Nodes missing from the component map are rejected and logged.
- Components originating from another repository are retained regardless of their component kind.
- For locally parsed code, classes, interfaces, and structs are preferred.
- If no class-like components exist, functions are accepted so procedural and C-oriented repositories still produce documentation targets.

The builder returns both the complete component map and the retained leaf-node identifiers. It does not itself generate prose; it supplies the graph inputs used by later documentation stages.

Source: [Dependency Graph Builder](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/dependency_graphs_builder.py)

### Upstream Component Enrichment

`load_upstream_components()` reads the code graph hub configuration and requests the producer repositories, published artifacts, component pages, and source files used by the current repository. For every upstream component it creates a `Node` with:

- A producer-repository namespace.
- The indexed source commit and a source URL.
- A temporary local file path containing the retrieved source text.
- Component kind, line range, and source excerpt.
- Dependencies on other retrieved upstream components.
- The artifact that publishes it and the local modules recorded as consumers.

The loader also augments local nodes with edges derived from `own_imports`. It batches source-file reads, limits each request to the configured batch size, and avoids self-edges. If the hub is not configured, returns an error, or provides invalid data, the loader logs a warning and returns an empty mapping. This makes upstream enrichment additive rather than a prerequisite for local documentation.

`UpstreamUnavailable` is the explicit exception used internally to distinguish hub failures from successful empty results. The public loader catches that failure, HTTP failures, and invalid JSON/value errors so callers can continue with the repository's own components.

Source: [Upstream Components](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/upstream_components.py)

### Domain Models

The models in this module define the graph's stable data contract.

| Model | Purpose | Important fields |
|---|---|---|
| `Node` | Represents a documented code component and its outgoing dependencies. | `id`, `name`, `component_type`, `file_path`, `depends_on`, source metadata, namespace metadata |
| `CallRelationship` | Represents a caller-to-callee relationship extracted from analysis. | `caller`, `callee`, `call_line`, `is_resolved` |
| `Repository` | Identifies the repository being analyzed. | `url`, `name`, `clone_path`, `analysis_id` |
| `AnalysisResult` | Packages a complete analysis response. | `repository`, `functions`, `relationships`, `file_tree`, `summary`, `visualization`, `readme_content` |
| `NodeSelection` | Describes a partial export or selected documentation set. | `selected_nodes`, `include_relationships`, `custom_names` |

`Node` supports both local and upstream components. Local nodes generally have no `source_repository`, while upstream nodes carry producer and artifact metadata. `get_display_name()` centralizes the fallback from an optional display name to the component name. Set-valued dependencies are serialized in sorted order by `DependencyParser.save_dependency_graph()` to make output stable across runs.

Sources: [Core Models](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/models/core.py) and [Analysis Models](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/models/analysis.py)

## Data Contracts and Invariants

### Component Identity

A local component ID is namespaced by the repository directory name and retains the analyzer's module and component identity. This prevents collisions when graphs combine local and upstream definitions. The `short_id` field preserves the unnamespaced analyzer ID for display and compatibility.

### Dependency Direction

`Node.depends_on` points from a component to the components it uses. A caller therefore owns outgoing edges to its callees. Leaf selection is performed by the graph traversal utilities over this dependency direction; consumers should rely on the returned leaf list rather than reimplementing the traversal policy.

### Deterministic Output

The parser sorts component IDs before serialization and converts dependency sets to sorted lists. Name-based callee fallback also iterates through sorted component IDs. These choices make graph files and downstream documentation reproducible when source input is unchanged.

### Graceful Degradation

Several incomplete-data cases are expected rather than fatal:

- A callee may be external or absent from the analyzer output.
- The hub may be disabled or unavailable.
- A graph leaf may not correspond to a parsed component.
- A repository may contain no class-like components.

The implementation logs these conditions, skips unsafe records, and preserves the largest useful local graph.

## Persistence Format

The saved graph is a JSON object keyed by namespaced component ID. Each value is the serialized `Node` model. A representative shape is:

```json
{
  "repository.module::Component": {
    "id": "repository.module::Component",
    "name": "Component",
    "component_type": "class",
    "file_path": "/workspace/repository/module.py",
    "relative_path": "module.py",
    "depends_on": ["repository.other::Dependency"],
    "source_code": "class Component: ...",
    "start_line": 1,
    "end_line": 12,
    "namespace": "repository",
    "short_id": "module::Component"
  }
}
```

The exact optional fields depend on analyzer output and whether the component came from the local repository or an upstream producer. Consumers should treat optional source, class, artifact, and display metadata as nullable or defaulted.

## Failure Handling and Observability

The module uses the standard Python logging system. Informational logs expose stage boundaries and counts, including files analyzed, functions and relationships found, components created, upstream components added, and leaves retained. Warnings identify invalid leaves, missing component records, and unavailable hub data. Debug logs record persistence and skipped type details.

The most useful operational checkpoints are:

- `DependencyParser.parse_repository()` for extraction failures.
- `DependencyParser._build_components_from_analysis()` for identifier or relationship mismatches.
- `load_upstream_components()` for hub and source retrieval problems.
- `validate_graph_completeness()` for graph consistency failures.
- Leaf filtering counters for unexpected parser output or component-type coverage.

## Integration Boundaries

- **Dependency-analysis core:** supplies `AnalysisService`, graph construction, leaf traversal, and graph validation used by this module.
- **Dependency analyzers:** provide language-specific structure and call-graph records consumed by `AnalysisService`.
- **Core configuration:** supplies repository paths, graph output paths, and file inclusion/exclusion patterns.
- **Shared utilities:** provide directory creation and related file operations.
- **Agent tools and code graph:** provide hub settings and upstream component/source retrieval.
- **Documentation generation:** consumes the component graph and selected leaves to create module documentation.

These integrations are intentionally one-way at this layer: Dependency Analyzer Utils assembles and normalizes analysis data but does not own language parsing, graph algorithms, or LLM-generated documentation.

## Extension Guidance

When adding a new analyzer field, preserve backward-compatible defaults in `Node` and pass the value through `_build_components_from_analysis()`. When adding a relationship source, normalize its identifiers through the same component-ID mapping used by local call-graph relationships. When changing persistence, retain sorted keys and sorted dependency lists so generated artifacts remain deterministic.

When changing upstream loading, keep producer commit metadata and source URLs attached to upstream nodes. Do not treat an unavailable hub as an empty successful producer response if callers need to distinguish those states; the current public contract intentionally logs and falls back to local-only analysis.

## Summary

Dependency Analyzer Utils is the graph boundary for CodeWiki's documentation pipeline. It combines language-independent graph models with repository parsing, deterministic ID normalization, optional upstream enrichment, graph validation, persistence, and leaf selection. Its central design property is resilient assembly: local analysis remains useful on its own, while managed upstream code can be added with provenance and dependency edges when the code graph is available.
