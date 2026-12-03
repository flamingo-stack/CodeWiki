# PHP Analyzer

The Php Analyzer module parses PHP source files with Tree-sitter and converts their declarations and dependency relationships into CodeWiki's language-independent analysis model. It identifies classes, abstract classes, interfaces, traits, enums, functions, and methods, while also recording relationships created by imports, inheritance, interface implementation, object construction, static calls, and PHP 8 constructor property promotion.

The module contains two core components:

- `NamespaceResolver` resolves PHP names against the current namespace and imported aliases.
- `TreeSitterPHPAnalyzer` parses a file, extracts nodes and relationships, and applies PHP-specific filtering and safety rules.

The implementation is in [`codewiki/src/be/dependency_analyzer/analyzers/php.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/be/dependency_analyzer/analyzers/php.py).

## Architecture Overview

The Php Analyzer is a language adapter within the dependency-analysis subsystem. It receives one PHP file at a time and emits `Node` and `CallRelationship` objects used by the broader dependency graph.

```mermaid
flowchart TD
    Input["PHP file path and source content"] --> Analyzer["TreeSitterPHPAnalyzer"]
    Analyzer --> Parser["Tree-sitter PHP parser"]
    Parser --> Ast["PHP abstract syntax tree"]
    Ast --> Namespace["NamespaceResolver"]
    Ast --> Nodes["Declaration nodes"]
    Ast --> Relationships["Dependency relationships"]
    Namespace --> Relationships
    Nodes --> Graph["CodeWiki dependency graph"]
    Relationships --> Graph
```

The analyzer is intentionally file-oriented. It does not resolve whether a referenced class exists elsewhere in the repository; instead, it normalizes the referenced name and marks generated relationships as unresolved for later graph processing.

## Inputs and Outputs

### Inputs

`analyze_php_file` accepts:

- `file_path`: the PHP file path used for filtering, identifiers, and source metadata.
- `content`: the complete file content as a string.
- `repo_path`: an optional repository root used to calculate stable relative paths and module identifiers.

### Outputs

The function returns a tuple containing:

1. A list of `Node` objects representing declarations found in the file.
2. A list of `CallRelationship` objects representing imports and dependency edges.

Each node includes source metadata such as the absolute or supplied file path, repository-relative path, start and end lines, extracted source code, documentation status, parameters, base classes, and a display name.

```mermaid
flowchart LR
    Arguments["file_path, content, repo_path"] --> Entry["analyze_php_file"]
    Entry --> Construct["Construct TreeSitterPHPAnalyzer"]
    Construct --> Filter["Template file filter"]
    Filter --> Parse["Parse PHP source"]
    Parse --> Result["nodes and call_relationships"]
```

## Analysis Pipeline

`TreeSitterPHPAnalyzer` performs analysis in three passes after creating a Tree-sitter parser:

1. **Namespace pass**: discovers namespace declarations and `use` statements.
2. **Node pass**: extracts declarations and source metadata.
3. **Relationship pass**: walks the tree again to emit dependency edges.

The parser uses Tree-sitter PHP's mixed PHP and HTML language entry point, which supports common PHP files that contain embedded markup. Parsing errors are logged rather than propagated to the caller. A recursion guard also prevents unusually deep syntax trees from overflowing the Python call stack.

```mermaid
sequenceDiagram
    participant Caller
    participant Analyzer as TreeSitterPHPAnalyzer
    participant Parser as TreeSitter PHP
    participant Resolver as NamespaceResolver

    Caller->>Analyzer: Create with path, content, and repository root
    Analyzer->>Analyzer: Check template exclusions
    Analyzer->>Parser: Parse UTF-8 source bytes
    Parser-->>Analyzer: Return syntax tree
    Analyzer->>Resolver: Register namespace and use statements
    Analyzer->>Analyzer: Extract declarations and metadata
    Analyzer->>Analyzer: Extract dependency relationships
    Analyzer-->>Caller: Return nodes and relationships
```

## NamespaceResolver

`NamespaceResolver` maintains the name context required to turn PHP references into fully qualified names.

### Resolution State

The resolver stores:

- `current_namespace`: the namespace declared by the file, normalized to single backslashes.
- `use_map`: an alias-to-FQN mapping populated from import statements.

### Registration Rules

`register_namespace` replaces escaped backslashes and records the current namespace.

`register_use` removes a leading backslash, normalizes separators, and derives the final class segment as the alias when an explicit alias is not supplied. For example, an import of `App\\Models\\User` defaults to the alias `User`.

The analyzer recognizes both ordinary imports and grouped imports such as `use App\\{User, Post};`. Aliases are preserved when present.

### Resolution Order

`resolve` applies the following order:

1. Return an empty input unchanged.
2. Normalize repeated backslashes.
3. Remove the leading slash from an already fully qualified name.
4. Resolve an exact alias from `use_map`.
5. Resolve the first segment of a qualified name when that segment is an alias.
6. Prefix an unqualified name with `current_namespace`.
7. Return the original name when no namespace context exists.

```mermaid
flowchart TD
    Name["Referenced PHP name"] --> Empty{{"Name is empty?"}}
    Empty -->|"Yes"| Original["Return unchanged"]
    Empty -->|"No"| Qualified{{"Starts with a leading slash?"}}
    Qualified -->|"Yes"| Strip["Remove leading slash"]
    Qualified -->|"No"| Alias["Check exact alias"]
    Strip --> Alias
    Alias -->|"Found"| Resolved["Return imported FQN"]
    Alias -->|"Not found"| PrefixAlias["Check first qualified segment"]
    PrefixAlias -->|"Found"| Join["Join alias target and suffix"]
    PrefixAlias -->|"Not found"| Namespace{{"Current namespace exists?"}}
    Namespace -->|"Yes"| AddNamespace["Prefix current namespace"]
    Namespace -->|"No"| Original
    Join --> Resolved
    AddNamespace --> Resolved
```

## Declaration Extraction

The node pass recognizes these Tree-sitter node types:

| PHP construct | Component type | Extracted identity |
| --- | --- | --- |
| Class | `class` | Class name |
| Abstract class | `abstract class` | Class name |
| Interface | `interface` | Interface name |
| Trait | `trait` | Trait name |
| Enum | `enum` | Enum name |
| Function | `function` | Function name |
| Method | `method` | Containing class and method name |

Methods are associated with the nearest containing class, interface, trait, or enum. A method name is represented as `ContainingClass.method`, while top-level declarations use their own names.

For each extracted declaration, the analyzer records:

- A component ID.
- Declaration and node types.
- Source and relative paths.
- Start and end line numbers.
- The declaration's source text.
- A preceding PHPDoc block, when one is found.
- Function or method parameters.
- Base classes and implemented interfaces for classes.
- The containing class name where applicable.

### Component IDs

When a namespace is available, the namespace becomes a dotted prefix. Otherwise, the path relative to `repo_path` becomes the prefix. The declaration name follows `::`, and methods include a dot between their class and method names.

Examples of the resulting shape are:

```text
Acme.Domain::Invoice
Acme.Domain::Invoice.calculate
src.Billing.Invoice::calculate
```

The `.php`, `.phtml`, or `.inc` suffix is removed from path-derived module identifiers, and path separators are converted to dots.

### Parameters and Base Classes

For functions and methods, the analyzer extracts variable names from simple, property-promotion, and variadic parameters. When a named or primitive type is present, it prefixes the variable name in the stored parameter text.

For classes and abstract classes, the analyzer collects names from both the `extends` base clause and the `implements` interface clause. These names remain in their source form in the node metadata, while relationship extraction separately applies namespace resolution.

### PHPDoc Detection

The analyzer first checks the previous named sibling for a `/**` comment. If that does not produce a result, it scans up to ten preceding lines and reconstructs a nearby docblock, stopping when unrelated content is encountered. The result populates `has_docstring` and `docstring`.

## Relationship Extraction

The relationship pass emits `CallRelationship` records for the following constructs:

| PHP syntax | Caller | Callee | Purpose |
| --- | --- | --- | --- |
| `use Vendor\\Type;` | File module ID | Imported type | File-level import dependency |
| `extends BaseType` | Declaring class | Resolved base type | Inheritance dependency |
| `implements Contract` | Declaring class or enum | Resolved interface | Contract dependency |
| `new Service()` | Containing class | Resolved constructed type | Object creation dependency |
| `Type::method()` | Containing class | Resolved target type | Static call dependency |
| Constructor property promotion | Containing class | Resolved parameter type | Typed promoted-property dependency |

All generated relationship records include the source line and use `is_resolved=False`. Name normalization changes namespace separators from backslashes to dots in relationship callees, matching the graph's module-style identifiers.

```mermaid
flowchart TD
    Declaration["PHP declaration or expression"] --> Kind{{"Relationship kind"}}
    Kind -->|"use"| FileCaller["File module ID"]
    Kind -->|"extends or implements"| TypeCaller["Declaring type ID"]
    Kind -->|"new or static call"| ClassCaller["Containing class ID"]
    Kind -->|"Promoted parameter type"| PromotedCaller["Containing class ID"]
    FileCaller --> Resolve["Resolve and normalize target name"]
    TypeCaller --> Resolve
    ClassCaller --> Resolve
    PromotedCaller --> Resolve
    Resolve --> Edge["CallRelationship with source line"]
```

### Built-In Type Filtering

The analyzer avoids creating dependency edges for PHP primitives and common built-ins. The filter includes scalar types such as `string`, `int`, `float`, and `bool`; special types such as `self`, `static`, `parent`, `mixed`, `never`, and `void`; and common built-in classes such as `Exception`, `Throwable`, `DateTime`, `Closure`, `Iterator`, and `stdClass`.

Filtering removes a leading namespace separator and compares the final name segment case-insensitively. This prevents standard language types from polluting the project dependency graph.

### Relationship Limitations

Relationships are syntactic observations rather than semantic resolution results. In particular:

- A relationship may point to a class that is not present in the indexed repository.
- Dynamic PHP calls and runtime service-container resolution are not inferred.
- The current implementation records the target type for static calls but does not record the called method name in the callee identifier.
- `use` relationships are emitted from direct namespace-use clauses and grouped imports; import aliases are resolved for expression and inheritance relationships through `NamespaceResolver`.

## Template and Error Handling

The analyzer skips files that match known template conventions:

- File suffixes `.blade.php`, `.phtml`, and `.twig.php`.
- Paths containing `views`, `templates`, or `resources/views` directory segments.

Skipped files produce no nodes or relationships because construction returns before parsing. This avoids treating presentation templates as ordinary PHP program modules.

Parsing and traversal are guarded in two ways:

- `MAX_RECURSION_DEPTH` is set to 100 for namespace, node, and relationship walks.
- `RecursionError` and other parsing exceptions are logged with the file path rather than raised by the public helper.

This behavior favors completing a repository-wide analysis even when an individual file is malformed or unusually nested.

## Public Entry Point

Use `analyze_php_file` as the module-level integration point. It constructs the analyzer and returns its collected results:

```python
from codewiki.src.be.dependency_analyzer.analyzers.php import analyze_php_file

nodes, relationships = analyze_php_file(
    file_path="src/Domain/Invoice.php",
    content=php_source,
    repo_path="/workspace/project",
)
```

The function does not expose the resolver directly. Consumers that need resolver state or intermediate analyzer data can instantiate `TreeSitterPHPAnalyzer`, but repository analysis should generally use the helper for a consistent interface across language analyzers.

## End-to-End Example

Given a PHP file with a namespace, an import, an inheritance relation, a constructed service, and a promoted constructor parameter, processing follows this pattern:

```php
<?php
namespace Acme\\Billing;

use Acme\\Payments\\Gateway;

class Invoice extends Document
{
    public function __construct(private Gateway $gateway)
    {
        $this->gateway = new Gateway();
    }

    public function issue(): void
    {
        Gateway::connect();
    }
}
```

The resulting graph evidence includes:

- A class node for `Invoice`.
- A method node for `Invoice.__construct` with the promoted parameter.
- A method node for `Invoice.issue`.
- An import relationship from the file module to `Acme.Payments.Gateway`.
- An inheritance relationship from the namespaced `Invoice` component to `Acme.Billing.Document`.
- A construction relationship from `Invoice` to `Acme.Payments.Gateway`.
- A promoted-parameter relationship from `Invoice` to `Acme.Payments.Gateway`.
- A static-call relationship from `Invoice` to `Acme.Payments.Gateway`.

The exact graph identity depends on the supplied repository root and file path, but the analyzer consistently preserves source locations for every emitted node and relationship.

## Operational Considerations

- Supply `repo_path` whenever possible so path-based component IDs are stable across invocations.
- Keep PHP source encoded as UTF-8 because the parser receives UTF-8 bytes.
- Treat `is_resolved=False` as an indication that later graph stages may need to match the relationship to an indexed declaration.
- Expect template files to be intentionally absent from the result.
- Use the source line fields on nodes and relationships when presenting dependency evidence or diagnostics.

## Summary

Php Analyzer provides CodeWiki's PHP-specific syntax adapter. `NamespaceResolver` establishes the namespace and import context, while `TreeSitterPHPAnalyzer` turns Tree-sitter's syntax tree into declarations and dependency edges. Its filtering, recursion limits, source metadata, PHPDoc extraction, and graceful error handling make it suitable for batch analysis of mixed PHP repositories, while leaving cross-file symbol matching to the broader dependency-analysis pipeline.
