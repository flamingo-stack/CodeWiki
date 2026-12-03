# Python Analyzer

The Python Analyzer extracts a repository-local dependency graph from Python source code. It parses a file with Python's built-in abstract syntax tree (AST) module, emits `Node` records for classes and top-level functions, and emits `CallRelationship` records for calls discovered while traversing those definitions.

The analyzer is implemented by [`PythonASTAnalyzer`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/analyzers/python.py). It is the Python-specific analyzer in the scripting-language analyzer family and supplies structured results to the broader dependency-analysis pipeline.

## Purpose And Scope

The Python Analyzer is designed for static structural analysis rather than runtime execution. It identifies:

- Class definitions, including their source ranges, docstrings, parameters metadata, and base-class names.
- Top-level synchronous and asynchronous function definitions.
- Calls made inside classes and top-level functions.
- Local inheritance relationships when a class inherits from another class declared in the same module.
- Stable component identifiers based on the file's repository-relative dotted module path.

It does not resolve imports, infer runtime dispatch, execute code, or create separate nodes for methods and nested functions. Calls that cannot be matched to a top-level definition in the same module are retained as unresolved name strings so downstream graph processing can still represent the observed edge.

## Position In The Dependency Pipeline

The analyzer sits below the dependency-analyzers layer and produces the shared model consumed by graph construction, clustering, and documentation-generation stages.

```mermaid
flowchart LR
    SourceFile["Python Source File"] --> Analyzer["Python AST Analyzer"]
    Analyzer --> Nodes["Node Records"]
    Analyzer --> Relationships["Call Relationship Records"]
    Nodes --> Graph["Dependency Graph"]
    Relationships --> Graph
    Graph --> Clustering["Clustering And Dependency Analysis"]
    Clustering --> Documentation["Documentation Generation"]
```

The analyzer uses the shared `Node` and `CallRelationship` models from the dependency-analyzer core. The models provide the common shape expected by other language analyzers and by consumers of the dependency graph.

## Architecture Overview

`PythonASTAnalyzer` extends `ast.NodeVisitor`. Its traversal maintains the current class and function context while collecting output in two lists:

- `nodes`: discovered classes and included top-level functions.
- `call_relationships`: inheritance and call edges.

The helper methods isolate path normalization, component-ID generation, base-class extraction, call-name extraction, and function filtering.

```mermaid
flowchart TD
    Input["File Path, Source Content, Repository Root"] --> Init["Initialize Analyzer State"]
    Init --> Parse["Parse With Python AST"]
    Parse --> Visit["Visit AST Nodes"]
    Visit --> ClassVisit["Visit Class Definitions"]
    Visit --> FunctionVisit["Visit Function Definitions"]
    Visit --> CallVisit["Visit Call Expressions"]
    ClassVisit --> Output["Nodes And Call Relationships"]
    FunctionVisit --> Output
    CallVisit --> Output
    Parse --> ErrorHandling["Log Syntax Or Analysis Error"]
```

## Component Model

### Python AST Analyzer

The constructor accepts:

| Argument | Description |
| --- | --- |
| `file_path` | Path of the Python file being analyzed. |
| `content` | Raw source text. |
| `repo_path` | Optional repository root used to calculate a relative path and module path. |

The analyzer splits the content into lines so each emitted node can include its original source code and line range. It also tracks `current_class_name` and `current_function_name` during traversal.

### Node Records

A class produces a `Node` with these notable values:

- `component_type` and `node_type`: `class`.
- `id`, `component_id`: `<dotted.module.path>::<ClassName>`.
- `name`: the class name.
- `display_name`: `class <ClassName>`.
- `source_code`: source from the definition's start line through its end line.
- `start_line` and `end_line`: AST-provided source boundaries.
- `has_docstring` and `docstring`: class documentation metadata.
- `base_classes`: extracted names from the class bases.
- `parameters`: `None` for classes.

A top-level function produces a `Node` with the same source and documentation metadata, but with:

- `component_type` and `node_type`: `function`.
- `id`, `component_id`: `<dotted.module.path>::<function_name>`.
- `display_name`: `function <function_name>`.
- `parameters`: names from `node.args.args`.
- `base_classes` and `class_name`: `None`.

Methods are traversed so their calls can be observed, but they are not emitted as separate `Node` records. Their calls are attributed to the containing class component.

### Call Relationship Records

Each relationship contains:

| Field | Meaning |
| --- | --- |
| `caller` | Component ID of the containing class or top-level function. |
| `callee` | Local component ID when resolved, otherwise the extracted call name. |
| `call_line` | Source line containing the call. |
| `is_resolved` | Whether the call name matched a top-level definition in the current module. |

Inheritance edges use the class component as the caller and the local base-class component as the callee when the base class has already been recorded in `top_level_nodes`.

## Module And Component Identifier Scheme

The analyzer first computes a module path from the file path:

1. Make the path relative to `repo_path` when a repository root is supplied.
2. Remove a `.py` or `.pyx` suffix.
3. Replace `/` and `\\` with dots.
4. Use the original path as a dotted fallback if path processing fails.

The resulting identifier is combined with `::`:

```text
<dotted.module.path>::<ComponentName>
```

For example, a file at `codewiki/src/be/dependency_analyzer/analyzers/python.py` yields a module path of `codewiki.src.be.dependency_analyzer.analyzers.python` when that path is relative to the repository root. The class identifier is therefore:

```text
codewiki.src.be.dependency_analyzer.analyzers.python::PythonASTAnalyzer
```

A method call inside `PythonASTAnalyzer` is attributed to the class identifier rather than to a method identifier.

## Traversal And Extraction Behavior

### Class Definitions

`visit_ClassDef` performs the following work:

1. Extracts base-class names from simple names and dotted attributes.
2. Creates and stores a class `Node`.
3. Adds the class to `top_level_nodes` by name.
4. Emits resolved inheritance relationships for bases already present in `top_level_nodes`.
5. Visits the class body with `current_class_name` set.
6. Clears the class context after traversal.

Base classes expressed through AST forms other than names or attributes are ignored. Inheritance resolution is module-local and depends on the base class being present in `top_level_nodes`.

### Function Definitions

Both `FunctionDef` and `AsyncFunctionDef` use `_process_function_node`.

Only functions encountered outside a class are emitted as nodes. The analyzer records the argument names from `node.args.args`; positional-only, keyword-only, variadic, and type-annotation details are not represented in the `parameters` field.

Functions whose names start with `_test_` are excluded from `nodes`. Their bodies are still traversed, so calls within an excluded function can still be recorded while it is the current function context.

### Call Expressions

`visit_Call` records calls only when traversal is inside a class or function. Calls at module scope are not recorded. The caller is:

- The containing class ID when the call occurs in a class, including a method body.
- The containing top-level function ID when the call occurs in a function.

The call target extraction supports simple names such as `build`, object attributes such as `service.run`, and longer attribute chains such as `package.service.run`. Calls to a curated set of Python built-ins and common built-in exception names are filtered out to reduce noise.

A simple call is resolved when its extracted name exactly matches a key in `top_level_nodes`. Otherwise, the extracted name is retained as the callee and `is_resolved` is `False`. Attribute calls are generally unresolved unless their complete extracted name happens to match a top-level node name.

## End-To-End Data Flow

```mermaid
sequenceDiagram
    participant Pipeline as Dependency Pipeline
    participant Analyzer as Python AST Analyzer
    participant AST as Python AST Module
    participant Models as Shared Models

    Pipeline->>Analyzer: Provide file path, content, and repository root
    Analyzer->>AST: Parse source content
    AST-->>Analyzer: Return syntax tree
    Analyzer->>Analyzer: Visit classes, functions, and calls
    Analyzer->>Models: Build Node records
    Analyzer->>Models: Build CallRelationship records
    Analyzer-->>Pipeline: Return nodes and relationships
```

## Public Entry Point

The module-level `analyze_python_file` function is the intended convenience entry point:

```python
nodes, relationships = analyze_python_file(
    file_path="src/example.py",
    content=source_text,
    repo_path="/workspace/repository",
)
```

It constructs `PythonASTAnalyzer`, invokes `analyze`, and returns:

```text
(List[Node], List[CallRelationship])
```

Although the function docstring describes classes, functions, methods, and relationships, the implementation returns exactly two collections: emitted nodes and call relationships. Methods are not separate nodes.

## Error Handling And Failure Modes

Parsing and traversal are protected by exception handling:

- `SyntaxWarning` is suppressed while parsing. This is intended to avoid noise from source patterns such as invalid escape sequences in analyzed files.
- `SyntaxError` produces a warning and leaves the output collections empty or partially populated if an earlier operation had already added records.
- Other exceptions produce an error log with traceback information.
- A failure while computing the module path is logged at debug level and falls back to a dotted version of the file path.

The analyzer does not raise parse failures to its caller. Pipeline callers should therefore treat empty results as potentially meaning either no discoverable components or an unparseable file and should use logs when diagnosing missing graph data.

## Processing Example

Given this source:

```python
class Base:
    """Base component."""


class Worker(Base):
    def run(self, value):
        return helper(value)


def helper(value):
    return value


async def async_helper(value):
    return helper(value)
```

The analyzer emits class nodes for `Base` and `Worker`, top-level function nodes for `helper` and `async_helper`, and a resolved inheritance edge from `Worker` to `Base`. The call from `Worker`'s `run` method to `helper` is attributed to `Worker` and resolves to the module-level `helper` node. The call from `async_helper` to `helper` is attributed to `async_helper` and also resolves.

The method `run` itself is not emitted as a node. Built-in calls such as `len(items)` are traversed but omitted from the relationship list.

## Operational Considerations

- Supply `repo_path` when stable repository-relative module identifiers are required. Without it, identifiers are based on the supplied file path.
- Use the same path convention across files so equivalent modules receive consistent IDs.
- Expect unresolved relationships for imported functions, methods, dynamically selected attributes, and calls whose names do not match a top-level definition in the current module.
- Treat class-level attribution as intentional: all calls made by methods are represented as calls from the class component.
- Keep in mind that only `node.args.args` is captured for function parameters.
- Avoid relying on this analyzer for semantic type resolution, import graphs, or runtime call-graph accuracy.

## Relationship To Other Modules

The Python Analyzer is one language-specific implementation under the dependency-analyzers area. The shared dependency-analysis core supplies the `Node` and `CallRelationship` contracts, while the broader dependency-analysis pipeline consumes the records alongside results from analyzers for other languages. Clustering and documentation-generation stages operate on the resulting graph rather than on Python AST nodes directly.

## Summary

Python Analyzer provides a lightweight, deterministic view of Python source structure. It combines AST-based definition discovery with context-aware call extraction, uses repository-relative fully qualified component IDs, preserves source and documentation metadata, and degrades gracefully when parsing or resolution is incomplete. Its output is intentionally structural: it is most useful as a consistent input to dependency graphs and generated documentation, not as a replacement for Python runtime or type analysis.
