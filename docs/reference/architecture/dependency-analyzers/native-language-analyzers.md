# Native Language Analyzers

The Native Language Analyzers module provides Tree-sitter-based dependency extraction for C and C++ source files. It converts parsed syntax trees into `Node` and `CallRelationship` objects consumed by the broader dependency-analysis pipeline.

The module contains two analyzers:

- `TreeSitterCAnalyzer` for C source and header files.
- `TreeSitterCppAnalyzer` for C++ source and header files.

Both analyzers receive a file path, file contents, and an optional repository root. They analyze the file during construction and retain extracted nodes and relationships on the analyzer instance. The convenience functions `analyze_c_file` and `analyze_cpp_file` return those two collections directly.

## Module Scope

Native Language Analyzers focuses on source-level structure and local relationships. It does not build the complete repository graph itself, resolve every cross-file symbol, or model compiler semantics. Instead, it emits normalized graph records for downstream dependency analysis.

```mermaid
flowchart LR
    SourceFiles["C and C++ Source Files"] --> CAnalyzer["TreeSitterCAnalyzer"]
    SourceFiles --> CppAnalyzer["TreeSitterCppAnalyzer"]
    CAnalyzer --> GraphRecords["Node and CallRelationship Records"]
    CppAnalyzer --> GraphRecords
    GraphRecords --> DependencyPipeline["Dependency Analysis Pipeline"]
    DependencyPipeline --> DependencyGraph["Dependency Graph and Clusters"]
```

## Architecture Overview

Each analyzer follows the same high-level sequence:

1. Store the file metadata and source content.
2. Create a Tree-sitter language and parser.
3. Parse UTF-8 source text into a syntax tree.
4. Traverse the tree recursively to identify declarations and definitions.
5. Traverse the tree again to identify relationships.
6. Store the resulting records in `nodes` and `call_relationships`.

The implementation imports `Parser` and `Language` from `tree_sitter`, uses `tree_sitter_c` or `tree_sitter_cpp` for the grammar, and shares the `Node` and `CallRelationship` models from `codewiki.src.be.dependency_analyzer.models.core`.

```mermaid
flowchart TD
    Input["File Path, Content, Repository Root"] --> Analyzer["Language-Specific Analyzer"]
    Analyzer --> Grammar["Tree-sitter C or C++ Grammar"]
    Grammar --> SyntaxTree["Syntax Tree"]
    SyntaxTree --> NodePass["Recursive Node Extraction"]
    SyntaxTree --> RelationshipPass["Recursive Relationship Extraction"]
    NodePass --> Nodes["Analyzer Nodes"]
    RelationshipPass --> Relationships["Analyzer Call Relationships"]
    Nodes --> Result["Analysis Result"]
    Relationships --> Result
```

## Shared Analyzer Contract

Both analyzer classes expose the following state after initialization:

| Attribute | Meaning |
| --- | --- |
| `file_path` | The analyzed path, stored as a `Path` object. |
| `content` | The original source text. |
| `repo_path` | The optional repository root used for relative paths and module identifiers. |
| `nodes` | Extracted graph nodes that the analyzer publishes as primary components. |
| `call_relationships` | Calls, inheritance, creation, and usage edges found during traversal. |

The constructor immediately calls `_analyze()`. Consequently, constructing an analyzer performs parsing and extraction synchronously. The public convenience functions return `List[Node]` and `List[CallRelationship]` tuples and are suitable for callers that do not need direct access to the analyzer object.

## Component Interaction

The two analyzers share the output model but differ in grammar and language-specific syntax handling.

```mermaid
flowchart LR
    ParserApi["Tree-sitter Parser API"] --> CGrammar["tree_sitter_c"]
    ParserApi --> CppGrammar["tree_sitter_cpp"]
    CGrammar --> CAnalyzer["TreeSitterCAnalyzer"]
    CppGrammar --> CppAnalyzer["TreeSitterCppAnalyzer"]
    CAnalyzer --> NodeModel["Node"]
    CAnalyzer --> RelationshipModel["CallRelationship"]
    CppAnalyzer --> NodeModel
    CppAnalyzer --> RelationshipModel
    NodeModel --> Downstream["Dependency Analysis Consumers"]
    RelationshipModel --> Downstream
```

## Identifier And Path Construction

### Module Paths

Both analyzers derive a module path from the file path:

1. If `repo_path` is available, they calculate the path relative to it.
2. Otherwise, they use the supplied file path as-is.
3. They remove the language-specific file extension.
4. They replace `/` and `\\` with `.`.

For example, a repository-relative path such as `src/math/vector.cpp` becomes `src.math.vector`. C removes `.c` and `.h`; C++ removes `.cpp`, `.cc`, `.cxx`, `.hpp`, and `.h`.

Component identifiers normally use the form `module.path::name`. C++ methods add their containing class using `module.path::Class.method`.

### Relative Paths And Source Locations

Every emitted `Node` includes the original file path, a repository-relative path when possible, source text for the syntax-tree span, and one-based start and end line numbers. The source span is formed from the corresponding lines in the original content.

## C Analyzer

The C implementation is defined in `codewiki/src/be/dependency_analyzer/analyzers/c.py` as `TreeSitterCAnalyzer`.

### Extracted C Components

The recursive node pass recognizes:

- Function definitions, represented as `function` nodes.
- Named structure definitions, represented as `struct` nodes.
- Typedef-based structures, represented as `struct` nodes using the typedef name.
- Global declarations, represented internally as `variable` entries for relationship lookup.

Function and structure records are appended to `nodes`. Global variable records are placed in the traversal lookup table so that usage edges can be recognized, but they are not appended to the public `nodes` list by the current implementation.

Every emitted C node has `has_docstring=False`, an empty `docstring`, no parameters, and no base-class metadata because those concepts are not extracted by this analyzer.

### C Relationships

The relationship pass recognizes two relationship categories:

- Function calls: a function body calling another non-system function creates a `CallRelationship` with the caller component ID, the called simple name, and a one-based call line. The edge is marked unresolved so the broader call-graph analyzer can resolve it across files.
- Global-variable usage: an identifier matching a locally discovered global variable creates a resolved relationship from the containing function to the variable component ID.

The analyzer filters a fixed set of common C and SDL library functions, including functions such as `printf`, `malloc`, `memcpy`, `SDL_Init`, and `SDL_Quit`. Calls outside that set are retained for downstream resolution.

```mermaid
flowchart TD
    CSource["C Source"] --> CTree["C Syntax Tree"]
    CTree --> CDefinitions["Functions, Structs, Global Declarations"]
    CDefinitions --> CNodes["Function and Struct Nodes"]
    CTree --> CCalls["Call Expressions"]
    CTree --> CIdentifiers["Identifiers"]
    CCalls --> CCallEdges["Unresolved Function Call Edges"]
    CIdentifiers --> CVariableCheck["Global Variable Lookup"]
    CVariableCheck --> CVariableEdges["Resolved Variable Usage Edges"]
```

### C Limitations

The C analyzer intentionally uses a lightweight extraction strategy:

- Called functions are initially represented by simple names rather than fully qualified cross-file IDs.
- Only identifiers matching the file's top-level variable lookup are treated as global-variable usage.
- System-function filtering is based on a hard-coded name set rather than headers or compiler metadata.
- Function declarator handling targets the identifier forms recognized by the current Tree-sitter traversal.

## C++ Analyzer

The C++ implementation is defined in `codewiki/src/be/dependency_analyzer/analyzers/cpp.py` as `TreeSitterCppAnalyzer`.

### Extracted C++ Components

The recursive node pass recognizes:

- `class_specifier` nodes as `class` components.
- `struct_specifier` nodes as `struct` components.
- Free function definitions as `function` components.
- Function definitions inside classes or structs as `method` entries with a class name.
- Global declarations as `variable` entries for relationship lookup.
- Namespace definitions as `namespace` entries in the traversal lookup table.

Classes, structs, and free functions are appended to `nodes`. Methods, global variables, and namespaces are retained in the internal lookup table but are not appended to the public `nodes` list by the current implementation.

Method IDs include the containing class, for example `source.module::Renderer.draw`. The `class_name` field on method records identifies that containing class. The analyzer also records source spans, line ranges, display names, and component types in the shared `Node` model.

### C++ Relationships

The C++ relationship pass recognizes four categories:

- Calls: a call expression creates a `calls` relationship. The analyzer extracts either an identifier or a field identifier from a field expression. It attempts to associate method names with a containing class and otherwise uses a local top-level lookup.
- Inheritance: a `base_class_clause` creates an `inherits` relationship from the containing class to each discovered base type.
- Object creation: a `new_expression` creates a `creates` relationship when the instantiated type is present in the local lookup table.
- Global-variable usage: identifiers matching a global variable create `uses` relationships from the containing function or method.

A fixed set of common library or language names is excluded from call extraction, including `printf`, `malloc`, `cout`, `cin`, `std`, `new`, and `delete`.

```mermaid
flowchart TD
    CppSource["C++ Source"] --> CppTree["C++ Syntax Tree"]
    CppTree --> Declarations["Classes, Structs, Functions, Methods, Namespaces"]
    CppTree --> Expressions["Calls, New Expressions, Identifiers"]
    CppTree --> Inheritance["Base Class Clauses"]
    Declarations --> CppNodes["Published Class, Struct, and Function Nodes"]
    Expressions --> CallEdges["Calls, Creates, and Uses Edges"]
    Inheritance --> InheritEdges["Inherits Edges"]
```

### C++ Method Resolution Strategy

For a call expression, the analyzer first extracts a called name. It then scans locally discovered class and struct records and uses `_class_has_method` to look for a matching method-like text pattern in the class source span. If a class is found, the relationship targets the class component ID. Otherwise, if the called name exists in the local lookup table, the relationship targets the corresponding local component ID.

This strategy is intentionally heuristic. It does not perform overload resolution, namespace-aware lookup, template instantiation, or type-aware dispatch.

## End-To-End Processing Flow

The following flow describes a typical call through `analyze_c_file` or `analyze_cpp_file`.

```mermaid
sequenceDiagram
    participant Caller as Analysis Caller
    participant Entry as Convenience Function
    participant Analyzer as Language Analyzer
    participant Parser as Tree-sitter Parser
    participant Models as Shared Graph Models
    Caller->>Entry: Provide path, content, and repository root
    Entry->>Analyzer: Construct analyzer
    Analyzer->>Parser: Parse UTF-8 source content
    Parser-->>Analyzer: Return syntax tree
    Analyzer->>Analyzer: Extract component definitions
    Analyzer->>Analyzer: Extract relationships
    Analyzer->>Models: Create Node and CallRelationship records
    Analyzer-->>Entry: Return nodes and relationships
    Entry-->>Caller: Return analysis tuple
```

## Output Semantics

### `Node` Records

The analyzers populate the shared `Node` model with:

- A stable component ID derived from the module path and symbol name.
- The source name and component type.
- Absolute or supplied file path and a relative path.
- The source-code span and one-based line boundaries.
- A display name in the form `component_type name`.
- Language-specific class information for C++ methods when available.

The distinction between records in the internal lookup table and records appended to `nodes` matters. Relationship extraction can refer to variables, methods, and namespaces even when those records are not returned as primary nodes.

### `CallRelationship` Records

Relationship records carry the caller, callee, source line, and, where supplied, a relationship type such as `calls`, `inherits`, `creates`, or `uses`. C function calls explicitly set `is_resolved=False`, while C local global-variable usage sets `is_resolved=True`. C++ relationships rely primarily on `relationship_type` and local IDs or names.

## Error And Edge-Case Behavior

The analyzers do not define an explicit parse-error or exception-handling layer. Tree-sitter parsing is invoked directly, and the resulting tree is traversed even when source is incomplete. Callers should therefore treat incomplete extraction as possible for malformed or unsupported syntax.

Path handling accounts for paths on different platforms. If relative-path calculation raises `ValueError`, the analyzer falls back to the original path string. If no repository root is supplied, identifiers are based on the supplied file path, which can produce less portable module IDs than repository-relative analysis.

## Integration Guidance

Use the language-specific entry point when the caller only needs records:

```python
from codewiki.src.be.dependency_analyzer.analyzers.c import analyze_c_file
from codewiki.src.be.dependency_analyzer.analyzers.cpp import analyze_cpp_file

c_nodes, c_relationships = analyze_c_file(file_path, content, repo_path)
cpp_nodes, cpp_relationships = analyze_cpp_file(file_path, content, repo_path)
```

For more detailed inspection, construct `TreeSitterCAnalyzer` or `TreeSitterCppAnalyzer` directly and read `nodes` and `call_relationships` after initialization.

## Maintenance Considerations

When extending this module, preserve the shared output contract and the distinction between local extraction and downstream resolution. Changes should be evaluated against the following compatibility points:

- Component ID formats must remain consistent with repository-wide graph consumers.
- Line numbers are one-based and should remain aligned with source display behavior.
- Relationship types should remain stable because downstream clustering may classify edges by type.
- Library-function filters should be updated cautiously because filtering changes graph density.
- New syntax support should be added to both node extraction and relationship extraction when a construct participates in both.
- Any decision to publish currently internal variables, methods, or namespaces as primary nodes should account for duplicate-node and identifier-resolution behavior downstream.

## Summary

Native Language Analyzers gives the dependency-analysis pipeline a structural view of C and C++ code without requiring a compiler. `TreeSitterCAnalyzer` extracts C functions and structures plus calls and global-variable usage. `TreeSitterCppAnalyzer` adds classes, methods, namespaces, inheritance, object creation, and C++ usage relationships. Both implementations use Tree-sitter for syntax recognition and emit the shared graph records expected by the rest of CodeWiki's dependency analysis system.
