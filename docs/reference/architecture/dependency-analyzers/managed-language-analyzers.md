# Managed Language Analyzers

## Introduction

The Managed Language Analyzers module extracts structural components and dependency relationships from C# and Java source files. It is the managed-language branch of the dependency analyzer family and provides Tree-sitter-backed parsers for the `Node` and `CallRelationship` models used by the broader dependency-analysis pipeline.

The module contains two analyzers:

- `TreeSitterCSharpAnalyzer` parses C# declarations and selected type relationships.
- `TreeSitterJavaAnalyzer` parses Java declarations, methods, type usage, method invocations, and object creation.

Both analyzers accept a file path, source content, and an optional repository root. They parse the content immediately during construction and retain extracted nodes and relationships on the analyzer instance. Convenience functions, `analyze_csharp_file` and `analyze_java_file`, return those two collections as a tuple.

## Role in the Dependency Analysis Pipeline

Managed Language Analyzers sit below the dependency-analyzers module and beside the native-language and scripting-language analyzer groups. The analyzers do not perform repository-wide symbol resolution or clustering themselves. Instead, they produce normalized facts that later stages can aggregate, resolve, and cluster.

```mermaid
flowchart TD
    SourceFiles["C# and Java Source Files"] --> Dispatcher["Dependency Analyzer Dispatcher"]
    Dispatcher --> CSharp["TreeSitterCSharpAnalyzer"]
    Dispatcher --> Java["TreeSitterJavaAnalyzer"]
    CSharp --> Facts["Nodes and Call Relationships"]
    Java --> Facts
    Facts --> CoreModels["Dependency Analyzer Core Models"]
    CoreModels --> Resolution["Resolution and Clustering Stages"]
```

The analyzers depend directly on the following concepts:

- Tree-sitter `Parser` and `Language` objects for syntax-tree construction.
- `tree_sitter_c_sharp` for C# grammar support.
- `tree_sitter_java` for Java grammar support.
- `Node` for declarations and source locations.
- `CallRelationship` for inferred caller-to-callee edges.

The dependency-analyzers dispatcher is responsible for selecting an analyzer for a file type. The dependency-analyzer core models define the output contract, while downstream dependency analysis can use the emitted identifiers and relationships without needing to understand Tree-sitter node types.

## Architecture Overview

```mermaid
flowchart LR
    Input["File Path, Content, Repository Root"] --> Analyzer["Language-Specific Analyzer"]
    Analyzer --> Language["Tree-Sitter Language Grammar"]
    Language --> SyntaxTree["Parsed Syntax Tree"]
    SyntaxTree --> Extraction["Declaration and Relationship Extraction"]
    Extraction --> NodeOutput["List of Node"]
    Extraction --> RelationshipOutput["List of CallRelationship"]
    NodeOutput --> Pipeline["Dependency Analysis Pipeline"]
    RelationshipOutput --> Pipeline
```

Each analyzer follows the same high-level lifecycle:

1. Store the path, source content, and optional repository root.
2. Initialize empty node and relationship collections.
3. Load the language-specific Tree-sitter grammar.
4. Parse UTF-8 encoded source content into a syntax tree.
5. Traverse the tree to emit declaration nodes.
6. Traverse the tree again to infer relationships.
7. Expose the collections directly or through the language-specific convenience function.

The two implementations share the lifecycle and output model but intentionally differ in the language constructs and relationship patterns they recognize.

## Component Interaction

```mermaid
sequenceDiagram
    participant Caller
    participant EntryPoint
    participant Analyzer
    participant TreeSitter
    participant Models

    Caller->>EntryPoint: analyze source file
    EntryPoint->>Analyzer: construct analyzer
    Analyzer->>TreeSitter: load grammar and parse UTF-8 content
    TreeSitter-->>Analyzer: syntax tree
    Analyzer->>Analyzer: extract declaration nodes
    Analyzer->>Analyzer: extract relationships
    Analyzer->>Models: create Node and CallRelationship values
    Analyzer-->>EntryPoint: analyzer collections
    EntryPoint-->>Caller: nodes and relationships
```

## Shared Identity and Source Metadata

### Module Paths

Both analyzers derive a module path from the file path. When a repository root is provided, they first make the file path relative to that root. If no root is provided, the path is used as supplied. The language extension is removed, and both forward and backslashes are converted to dots.

For example, a relative Java path such as `src/main/java/example/App.java` becomes a module path similar to `src.main.java.example.App`. A component identifier then appends `::` and the component name.

This convention gives declarations stable, file-derived identities:

```text
module.path::ComponentName
```

Java methods use the containing class as part of their component name:

```text
module.path::ClassName.methodName
```

### Relative Paths and Source Ranges

Each emitted `Node` includes:

- The original file path.
- A repository-relative path when a repository root is available.
- The complete source slice spanning the syntax node.
- One-based start and end line numbers.
- A display name composed from the detected component type and name.
- The component identifier used by dependency analysis.

The analyzers do not populate documentation metadata. In particular, emitted nodes set `has_docstring` to `False` and use an empty `docstring` value.

### Relationship Semantics

A `CallRelationship` records a caller, a callee, the source line where the relationship was inferred, and whether the relationship was resolved. Resolution is local and conservative:

- C# inheritance edges are marked resolved only when the base declaration is found among declarations extracted from the same file.
- Most C# type-use relationships and all Java relationships are emitted as unresolved, leaving broader resolution to later pipeline stages.
- The callee can therefore be either a component identifier or a language-level type name, depending on the extraction path.

## C# Analyzer

`TreeSitterCSharpAnalyzer` uses the C# Tree-sitter grammar and extracts declaration and type-use information from C# syntax trees.

### C# Declaration Extraction

The analyzer recognizes these declaration forms:

| Syntax form | Emitted component type | Notes |
| --- | --- | --- |
| Class declaration | `class`, `abstract class`, or `static class` | Modifiers are inspected to refine the type. |
| Interface declaration | `interface` | The identifier after the interface keyword is selected. |
| Struct declaration | `struct` | The identifier after the struct keyword is selected. |
| Enum declaration | `enum` | The identifier after the enum keyword is selected. |
| Record declaration | `record` | The identifier after the record keyword is selected. |
| Delegate declaration | `delegate` | The first identifier child is selected. |

The analyzer recursively visits the syntax tree. Declarations are stored in a name-to-node map while also being appended to the public node collection. That map is used when determining whether an inheritance target is declared in the same source file.

### C# Relationship Extraction

The relationship traversal recognizes the following patterns:

1. **Class inheritance**: A class base-list identifier creates an edge from the derived class to a locally declared base class. The edge is marked resolved.
2. **Property type usage**: A non-primitive property type creates an edge from the containing class to the type name.
3. **Field type usage**: A non-primitive field type creates an edge from the containing class to the type name.
4. **Method parameter usage**: A non-primitive parameter type creates an edge from the containing class to the parameter type.

The containing declaration can be a class, interface, struct, enum, record, or delegate. Relationships are attributed to the nearest recognized containing declaration.

### C# Built-In Filtering

C# relationships are suppressed for primitive and common framework types such as numeric types, `string`, `object`, `void`, collection interfaces, `Task`, `CancellationToken`, `DateTime`, `TimeSpan`, and `Guid`. This prevents common language and framework types from overwhelming project-level dependency graphs.

The filter is name-based and intentionally limited. A type name that is not in the built-in set is treated as a potential project dependency, even when it may ultimately resolve to an external library.

### C# Processing Flow

```mermaid
flowchart TD
    CSharpInput["C# Source Content"] --> CSharpParse["Parse with C# Grammar"]
    CSharpParse --> CSharpDeclarations["Visit Declaration Nodes"]
    CSharpDeclarations --> CSharpNodeMap["Build Local Declaration Map"]
    CSharpNodeMap --> CSharpNodes["Emit C# Node Values"]
    CSharpParse --> CSharpRelationships["Visit Relationship Nodes"]
    CSharpRelationships --> CSharpFilter["Filter Built-In Types"]
    CSharpFilter --> CSharpEdges["Emit C# CallRelationship Values"]
```

## Java Analyzer

`TreeSitterJavaAnalyzer` uses the Java Tree-sitter grammar and extracts a broader set of structural and behavioral relationships than the C# analyzer.

### Java Declaration Extraction

The analyzer recognizes these declaration forms:

| Syntax form | Emitted component type | Notes |
| --- | --- | --- |
| Class declaration | `class` or `abstract class` | The `abstract` modifier is detected. |
| Interface declaration | `interface` | The first declaration identifier is used. |
| Enum declaration | `enum` | The first declaration identifier is used. |
| Record declaration | `record` | The first declaration identifier is used. |
| Annotation type declaration | `annotation` | Annotation declarations are represented as nodes. |
| Method declaration | `method` | The method name is prefixed with its containing class when available. |

A Java method node is named using `ClassName.methodName`, then receives the standard module-qualified identifier. This lets method-level relationships use a stable caller identity while class-level relationships continue to use the class identity.

### Java Relationship Extraction

The relationship traversal recognizes five categories:

1. **Superclass relationships**: A class extending a non-built-in superclass creates an unresolved edge to the superclass name.
2. **Interface implementation**: Classes, enums, and records implementing non-built-in interfaces create unresolved edges to each interface.
3. **Field type usage**: A field whose type is not considered built-in creates an edge from its containing class to the field type.
4. **Method invocations**: An invocation with an identifiable object and method name is attributed to the containing method when possible, otherwise to the containing class. The analyzer attempts to infer the target type from a known node, a local variable declaration, or a class field.
5. **Object creation**: A `new` expression creates an edge from the containing class to the constructed type.

Method invocation extraction is deliberately conservative. It requires the syntax tree to expose an object identifier and method identifier, and it emits a type-oriented edge rather than a fully qualified method call edge.

### Java Built-In Filtering

The Java analyzer filters primitive and common standard-library names, including numeric wrappers, `String`, `Object`, collection types, `Optional`, and `void` or `Void`. Types outside this set are emitted as candidate dependencies and remain unresolved for later processing.

### Java Variable Type Inference

When a method invocation begins with an object identifier, the analyzer attempts to identify that object's type in two scopes:

1. Local variable declarations in the containing method block, including nested blocks.
2. Field declarations in the containing class.

If the object cannot be associated with a non-built-in type, no invocation relationship is emitted. This avoids inventing edges from unresolved variables but also means dynamic, inherited, or externally declared targets may not appear in the result.

### Java Processing Flow

```mermaid
flowchart TD
    JavaInput["Java Source Content"] --> JavaParse["Parse with Java Grammar"]
    JavaParse --> JavaDeclarations["Visit Type and Method Declarations"]
    JavaDeclarations --> JavaNodes["Emit Java Node Values"]
    JavaParse --> JavaRelationships["Visit Inheritance, Invocation, and Creation Nodes"]
    JavaRelationships --> JavaScope["Inspect Method Locals and Class Fields"]
    JavaScope --> JavaFilter["Filter Built-In Types"]
    JavaFilter --> JavaEdges["Emit Java CallRelationship Values"]
```

## Public Entry Points

### `TreeSitterCSharpAnalyzer`

The constructor accepts `file_path`, `content`, and an optional `repo_path`. Construction runs the complete analysis and exposes:

- `nodes`: extracted C# `Node` values.
- `call_relationships`: inferred C# `CallRelationship` values.

The helper `analyze_csharp_file(file_path, content, repo_path=None)` provides a functional entry point and returns `(nodes, call_relationships)`.

### `TreeSitterJavaAnalyzer`

The constructor accepts the same arguments and performs the same eager analysis contract. It exposes:

- `nodes`: extracted Java declaration and method `Node` values.
- `call_relationships`: inferred Java `CallRelationship` values.

The helper `analyze_java_file(file_path, content, repo_path=None)` returns `(nodes, call_relationships)`.

## Output Contract and Downstream Use

```mermaid
flowchart LR
    Declarations["Declarations"] --> Nodes["Node Records"]
    TypeUses["Type and Call Evidence"] --> Relationships["CallRelationship Records"]
    Nodes --> Graph["Dependency Graph"]
    Relationships --> Graph
    Graph --> Clusters["Dependency Clusters and Documentation Inputs"]
```

Downstream consumers should treat the output as syntax-derived evidence rather than a complete compiler-quality symbol graph. In particular:

- A relationship with `is_resolved=False` requires later name resolution if an exact component target is needed.
- A callee may be a short type name rather than a module-qualified identifier.
- Built-in filtering is language-specific and may exclude framework types that are relevant to a particular architectural analysis.
- The source line on a relationship identifies the declaration or expression that produced the edge, not necessarily the ultimate target definition.

## Error Handling and Operational Considerations

The analyzers do not define a custom parse-error strategy. They pass UTF-8 bytes to Tree-sitter and continue using the returned syntax tree. This allows Tree-sitter's error-tolerant parsing behavior to support partially invalid or incomplete files, but malformed syntax can reduce the declarations and relationships that are discovered.

Logging is configured through the module logger. The Java analyzer emits a debug message when a class has no detected superclass. Neither analyzer raises a domain-specific exception for an absent relationship; missing or unrecognized syntax generally results in omitted output.

Because analysis occurs during object construction, callers that process many files should instantiate analyzers through the convenience functions or equivalent dispatcher logic and consume the returned collections promptly. The source content, syntax tree during analysis, and extracted source slices can all contribute to per-file memory use.

## Limitations and Interpretation Guidelines

- **No import-based qualification**: Imports and package declarations are not used to qualify type names during relationship extraction.
- **No overload signatures**: Java method component names contain the class and method name but not parameter types.
- **Partial generic handling**: Generic types are reduced to their primary type identifier where supported.
- **Local-file resolution only in selected paths**: C# inheritance can be resolved against declarations from the same file; most other edges remain unresolved.
- **Shallow C# relationship coverage**: The C# analyzer does not emit method invocation or object-creation edges.
- **Syntax-shape dependence**: Extraction relies on the node types and child ordering exposed by the installed Tree-sitter grammars.
- **Name-based built-in suppression**: A short name can be filtered even when a project defines a type with the same name.
- **Nested declaration identity**: Recursive traversal can discover nested declarations, but identity and local lookup remain primarily file-module and short-name based.

These limitations are important when interpreting graph density, comparing C# and Java results, or designing later resolution stages.

## Summary

Managed Language Analyzers provide a common Tree-sitter-based ingestion layer for C# and Java. Both analyzers normalize declarations into `Node` records and inferred dependencies into `CallRelationship` records, while preserving file paths and source ranges for traceability. The C# implementation focuses on declarations, inheritance, and type-bearing members. The Java implementation additionally models methods, interface implementation, method invocations, variable type inference, and object creation.

Together, they give the dependency-analysis pipeline a language-aware structural view of managed-language repositories without coupling downstream graph processing to parser-specific syntax trees.
