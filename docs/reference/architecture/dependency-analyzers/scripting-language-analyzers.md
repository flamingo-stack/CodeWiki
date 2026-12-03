# Scripting Language Analyzers

The Scripting Language Analyzers module converts source code written in Python, JavaScript, TypeScript, and PHP into the shared dependency-analysis model. It discovers declarations, captures source and documentation metadata, and emits `CallRelationship` records for calls, inheritance, imports, construction, type usage, and other language-specific dependencies.

The module is a child of Dependency Analyzers and is deliberately focused on file-level syntax extraction. Repository-wide symbol resolution, graph construction, clustering, and documentation generation consume its output elsewhere in the dependency-analysis pipeline.

## Module Scope

The Scripting Language Analyzers module contains five core components across four analyzer implementations:

| Language | Core components | Parsing strategy | Main responsibility |
| --- | --- | --- | --- |
| JavaScript | `TreeSitterJSAnalyzer` | Tree-sitter JavaScript grammar | Extract JavaScript declarations, class members, calls, inheritance, and JSDoc type dependencies. |
| TypeScript | `TreeSitterTSAnalyzer` | Tree-sitter TypeScript grammar | Extract declarations, exports, interfaces, type aliases, enums, ambient declarations, and typed relationships. |
| PHP | `NamespaceResolver`, `TreeSitterPHPAnalyzer` | Tree-sitter PHP grammar | Resolve namespace aliases and extract PHP declarations and dependency relationships. |
| Python | `PythonASTAnalyzer` | Python standard-library AST | Extract classes, top-level functions, local inheritance, and calls made from classes or functions. |

The language-specific behavior is summarized below; implementation details remain grouped in this generated document.

## Architecture Overview

Each analyzer receives one file, its source content, and optionally the repository root. It parses the content with a language-specific parser, builds shared model objects, and returns the resulting collections to the dependency-analysis pipeline.

```mermaid
flowchart LR
    Source["Source File"] --> Dispatch["Language Analyzer Dispatch"]
    Dispatch --> JavaScript["JavaScript Analyzer"]
    Dispatch --> TypeScript["TypeScript Analyzer"]
    Dispatch --> PHP["PHP Analyzer"]
    Dispatch --> Python["Python AST Analyzer"]
    JavaScript --> Models["Node And CallRelationship"]
    TypeScript --> Models
    PHP --> Models
    Python --> Models
    Models --> Graph["Dependency Graph"]
```

The analyzers share the `Node` and `CallRelationship` contracts from the dependency-analysis model layer. They do not execute source code and generally do not prove that an unresolved target exists in another file. Instead, they preserve syntactic references so later graph stages can match them against repository-wide declarations.

## Common Processing Contract

Although implementation details differ by language, the analyzers follow a common conceptual flow:

1. Accept a file path, source content, and optional repository path.
2. Parse source bytes or text into an abstract syntax tree.
3. Identify declarations that should become graph nodes.
4. Track source ranges, relative paths, names, parameters, documentation, and inheritance metadata.
5. Identify dependency-bearing expressions and declarations.
6. Emit `Node` and `CallRelationship` collections.
7. Log parse or traversal failures without stopping analysis of unrelated files.

```mermaid
flowchart TD
    Input["File Path And Content"] --> Parse["Language-Specific Parse"]
    Parse --> Discover["Discover Declarations"]
    Discover --> Filter["Apply Top-Level And Built-In Filters"]
    Filter --> Extract["Extract Calls, Types, Imports, And Inheritance"]
    Extract --> Build["Build Shared Analysis Models"]
    Build --> Output["Return Nodes And Relationships"]
    Parse --> Failure["Log Parse Failure"]
```

## Shared Output Model

### `Node`

A `Node` represents a code entity that downstream graph processing can display or connect. Depending on the language, nodes may represent classes, abstract classes, interfaces, traits, enums, functions, methods, or exported declarations. Typical metadata includes:

- Stable component and node identifiers.
- The declaration name and display name.
- Component and node types.
- Absolute or supplied file path and repository-relative path.
- One-based start and end lines.
- The extracted source snippet.
- Parameters and base classes when available.
- Docstring or PHPDoc information when supported.

Identifier conventions are language-specific but generally combine a dotted module path with `::` and the declaration name. The Python, JavaScript, and TypeScript analyzers derive module paths from repository-relative file paths. PHP can use the current namespace as the identifier prefix and falls back to a path-derived module path.

### `CallRelationship`

A `CallRelationship` records a syntactic dependency from a caller to a callee. It commonly includes:

- Caller identity.
- Callee identity or unresolved name.
- One-based source line.
- An `is_resolved` flag where the analyzer supplies one.

Relationships can represent more than direct function calls. Depending on the language, they also represent inheritance, interface implementation, imports, object construction, typed constructor parameters, type annotations, member access, and JSDoc type references.

## Language-Specific Behavior

### JavaScript And TypeScript

The JavaScript and TypeScript analyzers both use Tree-sitter but have different extraction strategies.

`TreeSitterJSAnalyzer` focuses on JavaScript-shaped declarations and supports top-level functions, generator functions, classes, interfaces, exported functions, arrow functions, class methods, arrow-function fields, and JSDoc-derived types. It recognizes calls, awaited calls, object construction, class heritage, and selected `this` or `super` patterns. It also deduplicates relationships by caller, callee, and source line.

`TreeSitterTSAnalyzer` performs a broader entity-discovery pass before filtering declarations to the top level. It recognizes interfaces, type aliases, enums, ambient declarations, exports, type annotations, type arguments, `extends`, and `implements`. It intentionally excludes variables from the final node list, including variables that contain functions, while still using declaration information during relationship analysis.

The extraction details, identifier behavior, relationship semantics, and limitations are summarized in this document.

### PHP

`TreeSitterPHPAnalyzer` performs namespace discovery, declaration extraction, and relationship extraction as separate passes. It recognizes classes, abstract classes, interfaces, traits, enums, functions, and methods. It records PHPDoc blocks and filters language primitives and common built-in classes from dependency edges.

`NamespaceResolver` normalizes namespaces, imports, aliases, grouped imports, and qualified names. The analyzer uses it for inheritance, implementation, object construction, static calls, and PHP 8 constructor property-promotion dependencies.

Template-like files are intentionally skipped when their suffix or path matches configured template patterns. This prevents presentation files from being represented as ordinary PHP program modules.

Namespace resolution, node identity, relationship extraction, template filtering, and error handling are summarized in this document.

### Python

`PythonASTAnalyzer` extends Python's `ast.NodeVisitor`. It emits class nodes and top-level synchronous or asynchronous function nodes. Methods are traversed so their calls can be observed, but methods are attributed to the containing class rather than emitted as separate nodes.

The analyzer resolves inheritance and calls only against top-level declarations already discovered in the same module. Calls to common Python built-ins are filtered, while imported calls, attribute calls, and unknown names remain as unresolved relationship targets. Syntax warnings are suppressed during parsing, and syntax or traversal failures are logged.

Traversal behavior, component identifiers, call attribution, and failure modes are summarized in this document.

## Relationship Extraction Flow

The relationship categories differ slightly by language, but their role in the graph is consistent: preserve observable coupling between source entities.

```mermaid
flowchart TD
    Declaration["Declaration Context"] --> Calls["Function And Method Calls"]
    Declaration --> Construction["Object Construction"]
    Declaration --> Inheritance["Inheritance And Implementation"]
    Declaration --> Types["Type References"]
    Declaration --> Imports["Imports And Namespace Uses"]
    Calls --> Edge["CallRelationship"]
    Construction --> Edge
    Inheritance --> Edge
    Types --> Edge
    Imports --> Edge
    Edge --> Resolution["Later Repository-Wide Resolution"]
```

The analyzers are intentionally conservative. A relationship may be unresolved because the target is imported, declared in another file, dynamically selected, outside the supported grammar patterns, or simply not present in the indexed repository. An unresolved edge is therefore evidence of a syntactic reference, not proof that the target is missing.

## Error Handling And Operational Characteristics

- Parser initialization and file analysis are guarded so one malformed or unsupported file does not terminate a repository scan.
- Source line numbers are one-based and are retained for graph evidence and diagnostics.
- Repository-relative paths should be supplied whenever possible to keep module identifiers stable.
- Tree-sitter analyzers log grammar initialization and traversal errors; the Python analyzer logs syntax errors and other analysis failures.
- PHP analysis limits recursive traversal depth and skips configured template paths.
- Built-in filtering reduces graph noise, but the supported built-in sets are language-specific.
- Relationship deduplication is not identical across implementations. JavaScript explicitly tracks duplicate keys, while other analyzers may append observations independently.

## Boundaries And Limitations

The Scripting Language Analyzers module is not a compiler, type checker, runtime tracer, or complete import resolver. In particular:

- Cross-file imports and exports are not generally resolved to final declarations in this layer.
- Dynamic dispatch, reflection, dependency injection containers, and runtime metaprogramming are not inferred.
- Complex generic types, computed properties, and language-specific edge cases may be only partially represented.
- Identifier formats and resolution flags differ between language implementations and should be normalized by shared graph services when cross-language consistency is required.
- A relationship for member access may represent property access rather than an invocation.
- Empty output can mean that a file contains no supported declarations or that parsing failed; logs and source metadata should be consulted when diagnosing missing results.

## Integration Summary

The Scripting Language Analyzers module supplies the language-specific evidence used to assemble the dependency graph. Its output is consumed by the broader dependency-analysis and documentation workflows, while orchestration, graph persistence, clustering, and presentation remain outside the module. The child documents provide the implementation-level reference for each analyzer family without duplicating those details here.
