# Dependency Analyzers

The Dependency Analyzers module converts source files into a language-independent dependency representation. It parses source with either Python's standard AST or Tree-sitter grammars, identifies meaningful code entities, and emits `Node` and `CallRelationship` records for downstream graph construction, call-graph analysis, clustering, and documentation generation.

The module is deliberately language-specific at the parsing boundary but language-neutral at its output boundary. Every analyzer receives a file path, source content, and optional repository root, then reports source locations, extracted code, component identities, and relationships.

## Architecture Overview

```mermaid
flowchart LR
    Source["Source File"] --> Router["Language Analyzer Selection"]
    Router --> Python["Python AST Analyzer"]
    Router --> TreeSitter["Tree-sitter Analyzers"]
    Python --> Records["Node and CallRelationship Records"]
    TreeSitter --> Records
    Records --> Graph["Dependency Graph and Call Graph"]
    Graph --> Consumers["Clustering and Documentation"]
```

### Analysis Lifecycle

Each analyzer follows the same broad lifecycle:

1. Accept source text and establish a repository-relative module path.
2. Parse the text into an AST.
3. Extract declarations into `Node` objects with source ranges and metadata.
4. Traverse relevant AST regions to infer dependency edges.
5. Return nodes and relationships, allowing later stages to resolve cross-file names.

```mermaid
sequenceDiagram
    participant Caller as "Analysis Pipeline"
    participant Analyzer as "Language Analyzer"
    participant Parser as "AST Parser"
    participant Records as "Dependency Records"

    Caller->>Analyzer: Analyze file path, content, repository root
    Analyzer->>Parser: Parse source text
    Parser-->>Analyzer: AST
    Analyzer->>Analyzer: Extract declarations
    Analyzer->>Analyzer: Extract relationships
    Analyzer-->>Records: Nodes and CallRelationships
    Records-->>Caller: Language-neutral analysis result
```

## Supported Language Families

| Language | Analyzer | Parser strategy | Main entities | Relationship signals |
|---|---|---|---|---|
| C | `TreeSitterCAnalyzer` | Tree-sitter C | Functions, structs, global variables | Calls and global-variable usage |
| C++ | `TreeSitterCppAnalyzer` | Tree-sitter C++ | Classes, structs, functions, methods, namespaces, globals | Calls, inheritance, construction, variable usage |
| C# | `TreeSitterCSharpAnalyzer` | Tree-sitter C# | Classes, interfaces, structs, enums, records, delegates | Inheritance and type usage in fields, properties, and parameters |
| Java | `TreeSitterJavaAnalyzer` | Tree-sitter Java | Classes, interfaces, enums, records, annotations, methods | Inheritance, implementation, fields, method invocations, object creation |
| JavaScript | `TreeSitterJSAnalyzer` | Tree-sitter JavaScript | Classes, interfaces, functions, generators, arrow functions, methods | Calls, construction, inheritance, JSDoc types |
| TypeScript | `TreeSitterTSAnalyzer` | Tree-sitter TypeScript | Functions, classes, interfaces, types, enums, exports, variables | Calls, members, construction, annotations, generic types, inheritance |
| PHP | `TreeSitterPHPAnalyzer` | Tree-sitter PHP | Classes, abstract classes, interfaces, traits, enums, functions, methods | Imports, inheritance, implementation, construction, static calls, promoted properties |
| Python | `PythonASTAnalyzer` | Python `ast` | Classes and top-level synchronous or asynchronous functions | Local inheritance and calls, with built-ins filtered |

## Component Identity and Source Metadata

Most analyzers derive a dotted module path from the repository-relative file path, remove the language extension, and use `::` to separate that path from an entity name. Typical identities therefore have the form `package.module::ClassName` or `package.module::function_name`. Methods commonly extend the name with `.methodName`.

Every emitted node preserves:

- The original file path and repository-relative path.
- One-based start and end lines.
- A source-code excerpt covering the AST node.
- A component type and display name.
- Optional parameters, base classes, class names, and documentation text.

Relationship records include a caller, callee, source line, and, where supported, a relationship type such as `calls`, `inherits`, `creates`, or `uses`. Many cross-file edges are intentionally marked unresolved so downstream analysis can resolve them with repository-wide context.

## Language Analyzer Details

### C and C++ Analysis

`TreeSitterCAnalyzer` extracts functions and structs, while also detecting global variables for relationship analysis. It suppresses common C and SDL library calls, records calls from a containing function, and emits resolved local edges when a function references a file-level variable.

`TreeSitterCppAnalyzer` extends the model for object-oriented C++. It recognizes classes, structs, namespaces, free functions, methods, and global variables. It records calls, inheritance from base classes, object construction through `new`, and uses of global variables. Method identities include their containing class where that context is available.

### C# and Java Analysis

`TreeSitterCSharpAnalyzer` models common declaration forms including abstract and static classes, interfaces, structs, enums, records, and delegates. Rather than attempting full method-call resolution, it emphasizes type dependencies: base types, property types, field types, and method parameter types. Primitive and common framework types are excluded from those edges.

`TreeSitterJavaAnalyzer` captures Java declarations and methods, including abstract classes, records, annotations, and interfaces. It detects superclass and interface relationships, field types, method invocations by inspecting receiver and variable types, and object creation. Java primitive and common collection types are filtered out.

### JavaScript and TypeScript Analysis

`TreeSitterJSAnalyzer` supports JavaScript-family declarations, exported functions, arrow functions, classes, interfaces, methods, and generator functions. It deduplicates edges by caller, callee, and source line. In addition to calls, construction, and inheritance, it parses selected JSDoc tags such as `@param`, `@returns`, `@type`, `@typedef`, and `@interface` to infer type dependencies.

`TreeSitterTSAnalyzer` performs a broader entity pass before retaining declarations that are genuinely top-level. It recognizes functions, generators, arrow functions, classes, abstract classes, interfaces, type aliases, enums, exports, ambient declarations, and variables. Variables are represented during extraction but excluded from final nodes. Relationship extraction covers calls, `new` expressions, member access, type annotations, type arguments, and `extends` or `implements` clauses.

### PHP Analysis

`NamespaceResolver` maintains the current namespace and aliases from `use` statements. It resolves fully qualified names, aliases, grouped imports, and names relative to the current namespace.

`TreeSitterPHPAnalyzer` uses that resolver while extracting classes, abstract classes, interfaces, traits, enums, functions, and methods. It preserves PHPDoc where available, skips common template files and template directories, limits recursive traversal, and identifies imports, inheritance, interface implementation, object construction, static calls, and PHP 8 property-promotion dependencies. PHP built-ins and primitive types are filtered from dependency edges.

### Python Analysis

`PythonASTAnalyzer` uses `ast.NodeVisitor` and tracks the current class and function while traversing a module. It emits classes and top-level functions, including asynchronous functions, captures docstrings and parameters, records locally resolvable base-class edges, and creates call relationships for code inside classes or functions. Python built-ins and selected exception types are excluded. Syntax errors are logged and result in an empty or partial analysis rather than terminating the broader pipeline.

## Relationship Semantics

The analyzers use a common relationship vocabulary, although availability varies by language:

- **Calls**: a function, method, or class body invokes another entity.
- **Inherits**: a class or struct derives from a base type.
- **Creates**: code constructs an object or allocates an instance.
- **Uses**: code references a global variable, field, member, or imported type.
- **Type dependency**: a field, property, parameter, annotation, generic argument, or JSDoc type references another entity.

Edges may point to a simple name, a module-qualified identifier, or a namespace-normalized identifier. This is intentional: analyzers make local syntactic observations, while repository-wide components perform final resolution and graph assembly.

## Error Handling and Limitations

Parser initialization and per-file analysis are guarded in the JavaScript and TypeScript analyzers. PHP bounds recursive traversal and skips known template files. Python catches syntax errors. Other Tree-sitter analyzers rely on the parser and return the records collected during their analysis.

The module performs structural analysis rather than complete semantic compilation. Overloaded methods, imports across files, aliases, dynamic dispatch, macros, reflection, and framework-specific conventions may remain unresolved or produce approximate edges. Consumers should therefore treat `is_resolved=False` as a normal intermediate state, not as an analysis failure.

## Integration Contract

Language entry points return a pair of lists:

```python
nodes, relationships = analyze_language_file(file_path, content, repo_path)
```

`nodes` contains normalized component records. `relationships` contains dependency edges that downstream graph services can merge, resolve, cluster, and use for documentation generation. The analyzer layer does not own repository-wide discovery or final graph policy; it supplies source-grounded facts for those stages.

## Related Module Documentation

Detailed language group documentation is organized in the following generated pages:

- [Native Language Analyzers](native-language-analyzers.md)
- [Managed Language Analyzers](managed-language-analyzers.md)
- [Scripting Language Analyzers](scripting-language-analyzers.md)
