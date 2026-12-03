# Dependency Analysis Core

The Dependency Analysis Core module is the repository-intelligence layer of CodeWiki. It turns a local checkout or a GitHub repository into a filtered file tree, a collection of discovered functions, call relationships, summary statistics, and graph data suitable for visualization or downstream documentation generation.

The module is deliberately split into three responsibilities:

- **RepoAnalyzer** defines the repository boundary. It walks one or more repository paths, applies include and exclude rules, rejects unsafe filesystem entries, and records file metadata.
- **CallGraphAnalyzer** converts selected source files into language-independent nodes and call relationships by delegating parsing to language-specific analyzers.
- **AnalysisService** is the public orchestration façade. It clones remote repositories when necessary, coordinates structure and call-graph analysis, reads the root README, consolidates results, and cleans up temporary directories.

## Architecture Overview

```mermaid
flowchart TD
    Input["Local Path or GitHub URL"] --> Service["AnalysisService"]
    Service --> Structure["RepoAnalyzer"]
    Structure --> Tree["Filtered File Tree"]
    Tree --> Extract["CallGraphAnalyzer"]
    Extract --> Parsers["Language-Specific AST Parsers"]
    Parsers --> Nodes["Function Nodes"]
    Parsers --> Calls["Call Relationships"]
    Nodes --> Resolve["Resolve and Deduplicate"]
    Calls --> Resolve
    Resolve --> Output["AnalysisResult and Visualization Data"]
    Service --> Readme["Safe README Reader"]
    Service --> Cleanup["Temporary Repository Cleanup"]
    Readme --> Output
```

### Component Responsibilities

| Component | Responsibility | Primary Output |
| --- | --- | --- |
| `AnalysisService` | Coordinates cloning, filtering, parsing, consolidation, and cleanup | `AnalysisResult` or analysis dictionary |
| `RepoAnalyzer` | Builds a safe, filtered file tree for one or more paths | `file_tree` and structural summary |
| `CallGraphAnalyzer` | Extracts source files, dispatches parsers, resolves calls, and creates graph data | Functions, relationships, and Cytoscape elements |

The module depends on the surrounding dependency-analyzer model and utility layers for `AnalysisResult`, `Repository`, `Node`, `CallRelationship`, extension mappings, safe file access, cloning, and cleanup. Language-specific parsing is supplied by the Dependency Analyzers module; this module does not embed parser logic in the orchestration classes.

## End-to-End Processing Flow

```mermaid
sequenceDiagram
    participant Client
    participant Service as "AnalysisService"
    participant Repo as "RepoAnalyzer"
    participant Graph as "CallGraphAnalyzer"
    participant Parser as "Language Parser"

    Client->>Service: Request repository analysis
    Service->>Service: Clone and validate remote repository
    Service->>Repo: Build filtered file tree
    Repo-->>Service: File tree and summary
    Service->>Graph: Extract code files
    Graph->>Parser: Analyze each supported source file
    Parser-->>Graph: Nodes and call relationships
    Graph->>Graph: Resolve and deduplicate relationships
    Graph-->>Service: Graph data and visualization elements
    Service->>Service: Read root README safely
    Service->>Service: Build consolidated result
    Service->>Service: Remove temporary repository
    Service-->>Client: Return analysis result
```

## Public Analysis Modes

### Full Repository Analysis

`AnalysisService.analyze_repository_full` is the primary remote-repository workflow. It:

1. Clones the GitHub repository into a temporary directory.
2. Parses repository metadata from the URL.
3. Builds a filtered file tree with `RepoAnalyzer`.
4. Extracts source files and analyzes them with `CallGraphAnalyzer`.
5. Reads one of the conventional root README names.
6. Creates an `AnalysisResult` containing repository metadata, functions, relationships, file tree, summary, visualization data, and README content.
7. Cleans up the temporary clone before returning.

The `include_patterns` argument replaces the default include set. The `exclude_patterns` argument is merged with the default ignore set. This makes include patterns an allowlist while preserving baseline exclusions unless callers explicitly configure otherwise.

A notable lifecycle detail is that cleanup occurs before the result is returned. The `Repository.clone_path` value identifies the temporary analysis location, but callers must not assume that directory remains available after `analyze_repository_full` completes.

### Structure-Only Analysis

`AnalysisService.analyze_repository_structure_only` performs cloning and file-tree analysis without parsing functions or calls. It is appropriate when a caller needs repository inventory, file counts, or language-independent structure at lower cost.

The returned dictionary contains:

- `repository`: parsed repository metadata
- `file_tree`: the filtered nested tree
- `file_summary`: structural statistics plus `analysis_type: structure_only`

### Local Repository Analysis

`AnalysisService.analyze_local_repository` accepts a local path and returns a dictionary containing `nodes`, `relationships`, and `summary`. It can restrict files by language and cap the number of files with `max_files`, which defaults to 100.

The local workflow uses `RepoAnalyzer` with default settings, extracts code files, applies the optional language filter, truncates the list if needed, and delegates parsing to `CallGraphAnalyzer`. Unlike full remote analysis, it does not clone, read a README, or construct an `AnalysisResult` object.

### Compatibility Functions

The module retains `analyze_repository` and `analyze_repository_structure_only` as compatibility wrappers. Each creates a service, runs the corresponding method, and returns a two-item tuple whose second item is always `None`. New callers should prefer the methods on `AnalysisService` so the lifecycle and result types are explicit.

## Repository Boundary and File Tree

`RepoAnalyzer` recursively builds dictionaries representing directories and files. Directory entries contain `type`, `name`, `path`, and `children`. File entries additionally contain `extension` and an internal byte-size field used for summary calculation.

### Filtering Rules

Filtering is applied while walking the tree:

- Default include patterns are used unless `include_patterns` is supplied.
- Supplied include patterns replace, rather than extend, the defaults.
- Default ignore patterns are always active.
- Supplied exclude patterns are merged with the defaults.
- A path or filename matching an exclusion is skipped.
- A file not matching an include pattern is skipped.
- Symlinks and paths that resolve outside the repository root are rejected.
- Non-regular filesystem objects, such as sockets and devices, are ignored.
- Files classified by `third_party_reason` as copied libraries or generated/minified third-party code are omitted and recorded in `third_party_files`.
- Permission errors while enumerating a directory are handled by skipping the inaccessible children.

The service reports omitted third-party files by grouping them by reason and logging representative paths. This keeps generated documentation focused on code owned by the analyzed repository.

### Multiple Repository Trees

`RepoAnalyzer.analyze_repository_structure` also accepts a list of paths. Each tree is placed beneath a namespace derived from the repository directory name, and the result is wrapped in a `multi-repo` root. The summary includes total files, total size, repository count, and namespace names. This mode preserves each repository's relative paths while making collisions less likely during downstream analysis.

## Call Graph Construction

`CallGraphAnalyzer.analyze_code_files` resets its mutable state for each run, processes every selected file, resolves relationships, removes duplicate caller-callee pairs, and generates visualization data.

### File Discovery

`extract_code_files` traverses the file tree and recognizes extensions from `CODE_EXTENSIONS`. Each discovered file is represented by its relative path, name, normalized extension, and mapped language. The current implementation does not exclude tests or configuration files despite the method documentation describing such filtering; any such exclusions must therefore come from repository patterns or upstream tree construction.

### Parser Dispatch

The analyzer routes source content to language-specific functions:

| Language | Dispatch path |
| --- | --- |
| Python | Python AST analyzer |
| JavaScript | Tree-sitter JavaScript analyzer |
| TypeScript | Tree-sitter TypeScript analyzer |
| Java | Tree-sitter Java analyzer |
| C# | Tree-sitter C# analyzer |
| C | Tree-sitter C analyzer |
| C++ | Tree-sitter C++ analyzer |
| PHP | Tree-sitter PHP analyzer |

Each parser returns nodes and relationships. Nodes are indexed by their explicit identifier, or by a fallback composed of file path and function name. Parser failures are logged per file and do not abort the entire batch.

The service advertises Python, JavaScript, TypeScript, Java, C#, C, C++, PHP, Go, and Rust as supported languages. However, the current `CallGraphAnalyzer._analyze_code_file` dispatch table has no Go or Rust branches. Go and Rust files can therefore pass the service-level supported-language filter but will not produce nodes or relationships in this implementation. This distinction is important when interpreting language summaries and incomplete graphs.

### Relationship Resolution

Resolution builds a lookup from:

- Full function identifiers
- Function names
- Component identifiers
- The final method segment of a component identifier

For each relationship, the analyzer first tries the direct callee name and then, for dotted names, tries the full dotted name followed by its final segment. Resolved relationships are marked with `is_resolved = true`. Calls that cannot be matched remain in the output but are excluded from rendered graph edges.

Resolution is name-based rather than compiler-semantic. Overloaded methods, duplicate short names, dynamic dispatch, and ambiguous imports can therefore produce an approximate match.

### Deduplication

Relationships are deduplicated by the `(caller, callee)` pair. Multiple calls between the same two functions become one relationship, and the first occurrence is retained. Call-site detail beyond the retained relationship is not represented in the deduplicated graph.

## Output Model

A full analysis consolidates the following data:

- `repository`: URL, name, clone path, and analysis identifier
- `functions`: serialized `Node` values
- `relationships`: serialized `CallRelationship` values
- `file_tree`: filtered repository structure
- `summary`: structural counts, graph counts, analysis type, and analyzed languages
- `visualization`: Cytoscape-compatible nodes and resolved edges
- `readme_content`: root README text when safely readable

The graph summary distinguishes total nodes, resolved edges, and unresolved calls. This allows consumers to show graph completeness rather than treating every discovered call as a reliable edge.

### Visualization Shape

Visualization data uses Cytoscape-style elements. Function nodes include an identifier, display label, source file, node type, language, and CSS-like classes such as `node-function`, `node-method`, and language classes. Resolved call edges use caller and callee as source and target and retain the call line when available.

```json
{
  "data": {
    "id": "caller->callee",
    "source": "caller",
    "target": "callee",
    "line": 42
  },
  "classes": "edge-call"
}
```

## Safety and Resource Management

Repository paths are constrained during file-tree construction and source reading. `RepoAnalyzer` rejects symlinks and path escapes, while `CallGraphAnalyzer` and README loading use safe text readers. The service tracks cloned directories in `_temp_directories` and provides:

- `_cleanup_repository` for one directory
- `cleanup_all` for all tracked directories
- Destructor cleanup as a last-resort safeguard

Callers should still treat explicit cleanup as the dependable lifecycle boundary because destructor execution is controlled by Python garbage collection.

## Logging and Failure Behavior

The module uses structured debug and error logging to expose pipeline stages, file counts, language counts, parser failures, skipped third-party files, and cleanup activity.

Failure behavior differs by layer:

- Invalid or failed full analysis is wrapped as `RuntimeError` with repository-analysis context.
- Structure-only failures clean up any clone and raise a contextual `RuntimeError`.
- Individual source-parser failures are logged and skipped, allowing the rest of the repository to be analyzed.
- Unsafe or unreadable README files are logged as warnings and treated as absent.
- Permission failures during tree traversal omit inaccessible children rather than failing the complete scan.

## Performance and Operational Considerations

- Use structure-only analysis when call relationships are unnecessary.
- Use include and exclude patterns to reduce parsing volume before AST analysis.
- Use `max_files` for bounded local analysis, especially for large monorepositories.
- Expect memory usage to grow with the number of discovered nodes and relationships because the complete graph is retained in memory.
- Treat unresolved calls as normal output for dynamic languages and incomplete source selections.
- Do not rely on the temporary clone after a full or structure-only remote analysis returns.
- Check both the service's supported-language summary and actual function counts when analyzing Go or Rust, because dispatch support is currently narrower than the advertised list.

## Extension Points

The module can be extended without changing the service workflow by:

1. Adding a language mapping to `CODE_EXTENSIONS`.
2. Implementing a language-specific analyzer that returns compatible `Node` and `CallRelationship` values.
3. Adding a dispatch branch in `CallGraphAnalyzer._analyze_code_file`.
4. Adding language-specific visualization classes if the generated graph needs distinct styling.
5. Improving relationship resolution with import-aware or symbol-table-aware matching.
6. Preserving call multiplicity or call-site identity if downstream consumers need execution-frequency or source-level detail.

The cleanest architectural boundary is the parser contract: parsers discover language details, while `CallGraphAnalyzer` owns aggregation, normalization, resolution, deduplication, and visualization.

## Recommended Consumer Contract

Consumers should treat the result as an evidence graph rather than a compiler-verified dependency model:

- Use `file_tree` and structural summary for repository inventory.
- Use `functions` for symbol-level documentation inputs.
- Use `relationships` when unresolved calls must remain visible.
- Use `visualization.cytoscape.elements` for interactive graph rendering.
- Use `visualization.summary.unresolved_calls` to communicate graph uncertainty.
- Avoid assuming a function name uniquely identifies a symbol across a large repository.
- Handle empty parser results and partially analyzed repositories gracefully.

The Dependency Analysis Core module therefore provides the stable orchestration and normalization layer that connects repository discovery, language analyzers, security-aware file access, and documentation-oriented graph consumers.