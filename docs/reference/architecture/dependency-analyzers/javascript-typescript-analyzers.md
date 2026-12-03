# JavaScript and TypeScript Analyzers

The Javascript Typescript Analyzers module parses JavaScript and TypeScript source files with Tree-sitter and converts their syntax into dependency-graph data. It identifies top-level declarations, classes, interfaces, functions, methods, type declarations, enums, and exports, then emits `Node` objects and `CallRelationship` edges for calls, construction, inheritance, implementation, and type usage.

The module contains two complementary analyzers:

- `TreeSitterJSAnalyzer` in `codewiki/src/be/dependency_analyzer/analyzers/javascript.py` focuses on JavaScript-shaped extraction with support for JavaScript, JSX, TypeScript-like syntax, JSDoc types, and class members.
- `TreeSitterTSAnalyzer` in `codewiki/src/be/dependency_analyzer/analyzers/typescript.py` performs broader entity discovery with the TypeScript Tree-sitter grammar, including interfaces, type aliases, enums, ambient declarations, exports, and TypeScript annotations.

Both analyzers are file-oriented. Their public helper functions construct an analyzer, run it, and return a pair of node and relationship lists for downstream dependency graph construction.

## Role In The Dependency Analysis Pipeline

Javascript Typescript Analyzers is a child of Scripting Language Analyzers within Dependency Analyzers. The analyzers consume source text and file metadata, use the shared dependency model types, and provide graph-ready results to the broader dependency-analysis pipeline. Dependency Analyzer Utils and Dependency Analyzer Logging support the surrounding pipeline, while Dependency Analysis Core consumes the resulting graph entities.

```mermaid
flowchart LR
    SourceFiles["JavaScript And TypeScript Source Files"] --> Dispatcher["Dependency Analyzer Dispatch"]
    Dispatcher --> JSAnalyzer["TreeSitterJSAnalyzer"]
    Dispatcher --> TSAnalyzer["TreeSitterTSAnalyzer"]
    JSAnalyzer --> Results["Nodes And Call Relationships"]
    TSAnalyzer --> Results
    Results --> Graph["Dependency Graph Construction"]
    Graph --> Downstream["Documentation And Analysis Consumers"]
```

The module does not resolve imports across files by itself. It records names and local module paths so later graph stages can resolve or connect those references when repository-wide context is available.

## Responsibilities And Boundaries

### Responsibilities

- Initialize a Tree-sitter parser for the selected grammar.
- Parse UTF-8 source content into an abstract syntax tree.
- Derive a repository-relative module path from the file path.
- Extract source locations, source snippets, names, parameters, declaration kinds, and inheritance metadata.
- Identify relationships caused by calls, `new` expressions, member access, type annotations, type arguments, inheritance, and interface implementation.
- Preserve unresolved references instead of discarding them.
- Deduplicate relationships where the analyzer explicitly tracks relationship keys.
- Fail safely by logging parser or traversal errors and returning whatever results are available.

### Boundaries

- Import and export linking across files is not performed as a full module-resolution operation.
- Semantic type checking is not performed.
- Scope analysis is intentionally conservative and is used mainly to exclude nested declarations from top-level results.
- The analyzers do not execute source code.
- The JavaScript analyzer's JSDoc parsing is pattern-based rather than a complete JSDoc parser.

## Component Architecture

```mermaid
flowchart TD
    Input["File Path, Content, Repository Path"] --> JSFacade["analyze_javascript_file_treesitter"]
    Input --> TSFacade["analyze_typescript_file_treesitter"]
    JSFacade --> JSParser["JavaScript Tree-sitter Parser"]
    TSFacade --> TSParser["TypeScript Tree-sitter Parser"]
    JSParser --> JSExtract["JavaScript Entity And Relationship Extraction"]
    TSParser --> TSExtract["TypeScript Entity And Relationship Extraction"]
    JSExtract --> NodeModel["Node Model"]
    JSExtract --> RelationshipModel["CallRelationship Model"]
    TSExtract --> NodeModel
    TSExtract --> RelationshipModel
    NodeModel --> Output["Analyzer Result Tuple"]
    RelationshipModel --> Output
```

### `TreeSitterJSAnalyzer`

`TreeSitterJSAnalyzer` uses `tree_sitter_javascript.language()` to create a parser. It maintains:

- `nodes`, the ordered list of extracted `Node` objects.
- `call_relationships`, the list of extracted `CallRelationship` objects.
- `top_level_nodes`, a name-to-node index used while identifying calls and class members.
- `seen_relationships`, a set used to prevent duplicate relationships with the same caller, callee, and source line.

The JavaScript analyzer supports JavaScript file extensions and removes the extension when creating a dotted module path. It recognizes `.js`, `.ts`, `.jsx`, `.tsx`, `.mjs`, and `.cjs`.

### `TreeSitterTSAnalyzer`

`TreeSitterTSAnalyzer` uses `tree_sitter_typescript.language_typescript()` and performs a two-stage traversal:

1. Discover entities and retain their AST context, depth, and parent context.
2. Filter those entities to top-level declarations, create `Node` objects, and traverse again for relationships.

Its entity pass covers functions, generator functions, arrow functions, methods, classes, abstract classes, interfaces, type aliases, enums, variables, exports, lexical declarations, variable declarations, and ambient declarations. Variable entities are discovered but excluded from the final node list by `_should_include_node`.

## Extraction Model

### JavaScript Entity Extraction

The JavaScript analyzer traverses the AST and extracts:

- Class, abstract class, and interface declarations.
- Top-level function and generator declarations.
- Exported functions.
- Arrow functions and function expressions assigned to top-level variables.
- Methods in class bodies.
- Arrow-function class fields.

Class methods are indexed in `top_level_nodes` with a dotted key, while their `Node` component identifiers use the `module::Class.method` form. Class declarations and top-level functions use the `module::Name` form.

Function nodes include parameter names, source code, line boundaries, and display labels such as `function name`, `async function name`, `generator function name`, or `async generator name`. Class nodes include detected base classes and display labels for classes, abstract classes, and interfaces.

### TypeScript Entity Extraction

The TypeScript analyzer first stores intermediate entity dictionaries. Each dictionary can include:

- Name and declaration type.
- Declaration subtype.
- Source snippet and line range.
- Parameters.
- Base classes or implemented interfaces.
- Async or static flags where applicable.
- Export and declaration metadata.

The top-level filter excludes declarations nested inside function bodies and retains declarations under the program, export, module, ambient, or eligible module-block contexts. This prevents local helper functions and local variables from being promoted to repository-level graph nodes.

The final `Node` objects use the module path and entity name in the form `module.Name`. The public component identifier uses `module::Name`.

### Source Locations And Module Identity

Both analyzers derive a dotted module path from the repository-relative file path. For example, a repository-relative path such as `src/services/client.ts` becomes `src.services.client` after its extension is removed. The relative path is retained separately for display and source navigation.

Line numbers are one-based. Source snippets are extracted from the original UTF-8 content, so nodes can be traced back to their exact declaration ranges.

## Relationship Extraction

```mermaid
flowchart TD
    AST["Parsed Abstract Syntax Tree"] --> Scope["Track Current Top-Level Entity"]
    Scope --> Calls["Call And Await Expressions"]
    Scope --> Construction["New Expressions"]
    Scope --> Members["Member And Subscript Expressions"]
    Scope --> Types["Type Annotations And Type Arguments"]
    Scope --> Inheritance["Extends And Implements Clauses"]
    Scope --> JSDoc["JSDoc Types In JavaScript"]
    Calls --> Relationship["CallRelationship"]
    Construction --> Relationship
    Members --> Relationship
    Types --> Relationship
    Inheritance --> Relationship
    JSDoc --> Relationship
    Relationship --> Graph["Dependency Graph Input"]
```

### Calls And Await Expressions

The JavaScript analyzer recognizes `call_expression` nodes and calls nested inside `await_expression` nodes. The TypeScript analyzer recognizes call expressions and filters built-in function names through `_is_builtin_function`. The current built-in function set is empty, so filtering is extensible but conservative.

A callee may be an identifier, a member expression, a computed property, `super`, or `this`, depending on the analyzer. The resulting relationship records the caller, callee, and one-based call line. Local resolution is represented by the `is_resolved` field in the JavaScript analyzer; the TypeScript analyzer currently creates relationships with `is_resolved=False` in its relationship helper.

### Object Construction

`new` expressions produce relationships from the current entity to the constructed name. Built-in filtering is applied by the TypeScript analyzer. The JavaScript analyzer creates a relationship using the extracted constructor name and marks it unresolved.

### Member Access

The TypeScript analyzer emits relationships for member expressions when it finds a property identifier. This captures property-oriented coupling but can also be broader than a strict call graph because a member access does not necessarily invoke a function. Subscript relationships are reserved by `_extract_subscript_relationship` but are currently not implemented.

### Inheritance And Implementation

The analyzers detect `extends` relationships. The TypeScript analyzer also detects `implements` relationships and records interface names alongside base classes. The JavaScript analyzer reads class heritage nodes and records base-class relationships.

### Type Dependencies

The TypeScript analyzer walks type annotations and type arguments, ignores a small set of primitive built-in types, and emits links to locally discovered entities when possible. Unknown type names are retained as unresolved relationship targets.

The JavaScript analyzer extracts type references from JSDoc tags including `@param`, `@return`, `@returns`, `@type`, `@typedef`, and `@interface`. It expands generic, union, and primary type names, then ignores common JavaScript, DOM, and generic type parameters such as `Array`, `Promise`, `Element`, `T`, and `U`.

### Constructor Parameter Dependencies

For TypeScript classes, constructor parameter annotations are inspected after a class is retained as a top-level entity. A parameter type that differs from the class name creates an unresolved relationship from the class to the dependency type.

## End-To-End Processing Flow

```mermaid
sequenceDiagram
    participant Caller as "Dependency Analyzer"
    participant Facade as "Analyzer Facade"
    participant Parser as "Tree-sitter Parser"
    participant Analyzer as "Analyzer Instance"
    participant Models as "Node And CallRelationship Models"

    Caller->>Facade: Provide file path, content, and repository path
    Facade->>Analyzer: Construct JavaScript or TypeScript analyzer
    Analyzer->>Parser: Initialize grammar-specific parser
    Parser-->>Analyzer: Parser or initialization failure
    Analyzer->>Parser: Parse UTF-8 source content
    Parser-->>Analyzer: Abstract syntax tree
    Analyzer->>Analyzer: Extract declarations and relationships
    Analyzer->>Models: Build nodes and relationship records
    Models-->>Facade: Return node list and relationship list
    Facade-->>Caller: Return analyzer result tuple
```

## Public Entry Points

### `analyze_javascript_file_treesitter`

This helper accepts `file_path`, `content`, and an optional `repo_path`. It constructs `TreeSitterJSAnalyzer`, invokes `analyze`, and returns `(nodes, call_relationships)`. Unexpected failures are logged and converted to empty lists.

### `analyze_typescript_file_treesitter`

This helper has the same input and output contract for TypeScript analysis. It constructs `TreeSitterTSAnalyzer`, invokes `analyze`, and returns `(nodes, call_relationships)`. Unexpected failures are logged and converted to empty lists.

## Error Handling And Observability

Parser initialization is guarded separately from analysis. If Tree-sitter language construction fails, the analyzer stores a null parser and skips processing rather than raising from the normal analysis path. Parse and traversal failures are logged with file context; the JavaScript analyzer includes traceback information for major failures.

Debug logging reports parser activity and result counts. Fine-grained extraction failures generally log at debug level so malformed or unsupported syntax does not interrupt analysis of the rest of a repository.

## Important Behavioral Details

### Duplicate Handling

The JavaScript analyzer deduplicates relationships using `(caller, callee, call_line)`. The TypeScript analyzer's `_add_relationship` appends a new relationship directly and does not apply the same deduplication key. Consumers should therefore avoid assuming that both analyzers have identical duplicate behavior.

### Resolution Semantics

Resolution is local and syntax-oriented, not a complete repository-wide symbol-resolution system. A relationship can point to a name that is not declared in the current file. Such relationships are intentionally retained so later dependency-analysis stages can attempt cross-file resolution.

### Declaration Filtering

The JavaScript analyzer generally limits function extraction to top-level declarations while separately collecting class methods. The TypeScript analyzer discovers nested entities first, then uses AST ancestry and function-body checks to decide which declarations become final nodes.

### Export Handling

Both analyzers recognize exported declarations. The JavaScript analyzer handles exported function declarations and special-cases anonymous default functions. The TypeScript analyzer additionally recognizes exported classes, interfaces, arrow functions, and default calls.

## Integration With Neighboring Modules

Javascript Typescript Analyzers supplies the language-specific side of Dependency Analyzers and Scripting Language Analyzers. Dependency Analysis Core receives the resulting `Node` and `CallRelationship` records for graph construction. Dependency Analyzer Utils can provide shared traversal or normalization support around the analyzers, and Dependency Analyzer Logging provides the surrounding logging conventions.

The module is intentionally focused on syntax extraction. Repository orchestration, file selection, graph persistence, documentation generation, and frontend presentation belong to their respective modules in the module tree and should consume this module's result contract rather than duplicate parsing logic.

## Limitations And Extension Points

- Import declarations and re-export targets are not resolved into explicit cross-file edges here.
- TypeScript generic and complex type expressions are only partially traversed.
- Computed property and subscript analysis is incomplete in the TypeScript analyzer.
- Member-expression relationships may represent access rather than invocation.
- JavaScript JSDoc parsing uses regular expressions and can miss unusual formatting or nested type syntax.
- The TypeScript analyzer currently excludes variables from final nodes, even when a variable contains a function.
- Relationship identifier conventions differ internally between analyzers and should be normalized by a shared graph layer if stable cross-language identity is required.

Potential improvements include shared relationship construction, consistent component identifiers, import-aware module resolution, stronger scope tracking, duplicate suppression for TypeScript relationships, and richer handling of aliases, namespaces, computed properties, and subscript expressions.

## Summary

Javascript Typescript Analyzers converts JavaScript and TypeScript syntax into graph-oriented declarations and dependency edges. `TreeSitterJSAnalyzer` provides JavaScript-oriented extraction with JSDoc support and explicit class-member handling, while `TreeSitterTSAnalyzer` provides broad TypeScript entity discovery and relationship extraction. Together they form the language-specific parsing boundary between source files and the dependency graph used by the rest of CodeWiki.
