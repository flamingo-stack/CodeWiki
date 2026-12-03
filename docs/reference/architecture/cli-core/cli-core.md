# Cli Core

## Overview

The Cli Core module is the command-line integration layer for CodeWiki. It turns repository analysis and documentation generation into an operable CLI workflow by coordinating configuration, backend generation, progress reporting, optional HTML publishing, and Git operations.

The module has four primary responsibilities:

- **Generation orchestration:** `CLIDocumentationGenerator` adapts the backend documentation generator to CLI concerns such as progress stages, job state, logging, output collection, and error translation.
- **Configuration persistence:** `ConfigManager` stores non-sensitive model settings in a versioned JSON file and stores provider API keys in the operating system keyring.
- **Repository operations:** `GitManager` validates repositories, checks worktree state, creates documentation branches, commits generated output, and derives GitHub comparison URLs.
- **Static viewer creation:** `HTMLGenerator` combines generated module metadata with a packaged viewer template to produce an `index.html` suitable for local viewing or GitHub Pages.

The implementation is in the `codewiki/cli` package and integrates with backend services under `codewiki/src/be`, shared configuration under `codewiki/src/config.py`, and CLI model and utility modules.

## Architecture Overview

```mermaid
flowchart TD
    CliCommand["CLI command"] --> ConfigManager["ConfigManager"]
    CliCommand --> GitManager["GitManager"]
    CliCommand --> Generator["CLIDocumentationGenerator"]
    Generator --> BackendConfig["Backend configuration"]
    Generator --> BackendGenerator["DocumentationGenerator"]
    Generator --> Progress["ProgressTracker"]
    Generator --> Job["DocumentationJob"]
    BackendGenerator --> Analysis["Dependency analysis"]
    BackendGenerator --> Clustering["Module clustering"]
    BackendGenerator --> Markdown["Markdown and metadata output"]
    Generator --> HTML["HTMLGenerator"]
    HTML --> Viewer["index.html"]
    GitManager --> Branch["Documentation branch"]
    GitManager --> Commit["Documentation commit"]
    ConfigManager --> Json["Versioned config JSON"]
    ConfigManager --> Keyring["System keyring"]
```

## Runtime Boundaries

Cli Core is an adapter rather than an independent documentation engine. `CLIDocumentationGenerator` delegates repository analysis, module clustering, and documentation generation to the backend `DocumentationGenerator`. The CLI layer supplies the backend with a configuration assembled from CLI settings, then observes and reports the operation through job and progress objects.

The main runtime boundaries are:

| Boundary | Responsibility | Data exchanged |
| --- | --- | --- |
| CLI and configuration | Load and persist user choices and credentials | `Configuration`, provider settings, keyring values |
| CLI and backend | Translate CLI options into backend settings | `BackendConfig`, agent instructions, token limits |
| Backend and output directory | Write generated documentation and metadata | Markdown files, JSON module trees, `metadata.json` |
| Output directory and viewer | Embed documentation indexes and metadata into a static page | `module_tree.json`, `metadata.json`, `index.html` |
| CLI and Git | Place generated artifacts into a repository workflow | Branch names, commit hashes, remote URLs |

## Documentation Generation

### CLIDocumentationGenerator

`CLIDocumentationGenerator` is the central coordinator for a CLI generation job. It accepts a repository path, output directory, configuration dictionary, verbosity flag, optional HTML generation, and an optional diagrams directory.

During initialization it creates a five-stage `ProgressTracker` and a new `DocumentationJob`. It also records repository, output, and model display metadata in the job. The displayed LLM configuration includes the main model, clustering model, and main provider base URL.

Before generation begins, the class configures the backend logger named `codewiki.src.be`. Verbose mode emits informational messages to standard output; non-verbose mode suppresses informational and debug messages while retaining warnings and errors on standard error. Propagation is disabled to prevent duplicate log lines.

### Generation Lifecycle

```mermaid
sequenceDiagram
    participant User as "CLI user"
    participant Gen as "CLIDocumentationGenerator"
    participant Backend as "DocumentationGenerator"
    participant Tracker as "ProgressTracker"
    participant Output as "Output directory"
    participant Viewer as "HTMLGenerator"

    User->>Gen: Start generation
    Gen->>Gen: Start DocumentationJob
    Gen->>Backend: Build BackendConfig from CLI settings
    Gen->>Tracker: Run dependency analysis stage
    Backend->>Backend: Build dependency graph
    Backend-->>Gen: Components and leaf nodes
    Gen->>Tracker: Run module clustering stage
    Backend->>Backend: Load or create module tree
    Backend-->>Output: Save module tree JSON
    Gen->>Tracker: Run documentation stage
    Backend->>Backend: Generate module documentation
    Backend-->>Output: Write Markdown and metadata
    opt HTML requested
        Gen->>Viewer: Generate static viewer
        Viewer-->>Output: Write index.html
    end
    Gen->>Gen: Verify metadata and complete job
    Gen-->>User: Return DocumentationJob
```

The normal workflow is implemented in `generate()` and `_run_backend_generation()`:

1. The job is started and the CLI context is enabled for the backend.
2. `BackendConfig.from_cli()` receives per-provider models, API keys, base URLs, API versions, token limits, temperature settings, token field names, module size limits, maximum depth, agent instructions, and the optional diagrams directory.
3. Dependency analysis builds the component graph and identifies leaf nodes. The job records analyzed component and leaf-node counts.
4. Module clustering loads a cached first module tree when available, otherwise invokes the clustering backend. The resulting tree is saved to both configured module-tree files.
5. If clustering returns an empty tree while leaf nodes exist, the generator creates synthetic modules. The `CODEWIKI_MAX_FILES_PER_MODULE` environment setting controls the batch size and defaults to five files per module. This prevents the entire repository from falling back into one oversized context.
6. Oversized pages are split before documentation generation so generated prompts remain within the configured source budget.
7. A plan-only mode can stop after building and writing the generation plan. In that mode no documentation is generated.
8. Documentation generation invokes the backend for each module, creates repository metadata, and records generated Markdown and JSON files in the job.
9. When configured, Mermaid diagrams are extracted from Markdown files into the separate diagrams directory and an index README is created there.
10. Optional HTML generation runs as a fourth progress stage. Finalization verifies `metadata.json`, creates a fallback copy from the job if necessary, and completes the job.

### Progress and Failure Semantics

The generator exposes five logical stages through `ProgressTracker`: dependency analysis, module clustering, documentation generation, optional HTML generation, and finalization. Backend failures are wrapped as `APIError` instances with stage-specific context. Existing `APIError` exceptions are preserved after the job is marked failed. Unexpected exceptions also mark the job failed before being re-raised.

The returned `DocumentationJob` therefore acts as the durable summary of a successful run, while failed runs retain their error state for callers that handle the exception.

## Configuration Management

### ConfigManager

`ConfigManager` separates sensitive credentials from ordinary settings:

- Non-sensitive settings are stored in `~/.codewiki/config.json`.
- Cluster, main, and fallback provider API keys are stored through the `keyring` library using the `codewiki` service.
- Configuration files carry version `1.0`, allowing future migration logic to distinguish older formats.

The manager lazily caches keys and configuration in memory. `load()` reads and parses the JSON file, reconstructs a `Configuration` object, and attempts to load all three provider keys. Keyring failures do not prevent non-sensitive configuration from loading, but they leave unavailable keys as `None`.

`save()` updates only arguments supplied by the caller. It creates the configuration directory when needed, loads an existing configuration when present, validates the configuration once required model fields are available, writes keys to the keyring, and safely writes the JSON settings. File-system failures become `ConfigurationError`; unavailable keyring storage also becomes `ConfigurationError` during a save operation.

### Configuration Flow

```mermaid
flowchart LR
    CliSettings["CLI settings"] --> Save["ConfigManager.save"]
    Save --> Validate["Validate model configuration"]
    Validate --> File["Write config.json"]
    Validate --> Secure["Write provider keys"]
    Secure --> Keyring["System keyring"]
    File --> Load["ConfigManager.load"]
    Keyring --> Load
    Load --> Config["Configuration object"]
    Config --> Ready{{"Complete configuration?"}}
    Ready -->|"yes"| Generate["Allow generation"]
    Ready -->|"no"| Setup["Require setup"]
```

`is_configured()` requires both a complete `Configuration` and all three provider API keys. This is stricter than `load()`: a configuration file can be loaded successfully while still being incomplete for generation. `delete_api_keys()` removes all provider credentials, and `clear()` removes both credentials and the configuration file.

## Git Integration

### GitManager

`GitManager` wraps GitPython for repository-specific documentation workflows. It resolves the supplied path, searches parent directories for a Git repository, and raises `RepositoryError` with setup guidance when no repository is found.

The manager supports the following operations:

- `check_clean_working_directory()` reports modified and untracked files, limiting each category to the first three entries in the status message.
- `create_documentation_branch()` refuses to branch from a dirty worktree unless `force=True`. It creates a timestamped branch named `docs/codewiki-YYYYMMDD-HHMMSS`, adds a numeric suffix on collision, and checks out the new branch.
- `commit_documentation()` stages the documentation path and creates a generated-documentation commit, using a default message when none is supplied.
- `get_remote_url()`, `get_current_branch()`, and `get_commit_hash()` expose repository context for metadata and user feedback.
- `branch_exists()` checks local branch names.
- `get_github_pr_url()` converts GitHub SSH remotes to HTTPS and returns a compare URL for the generated branch. Non-GitHub remotes and repositories without an `origin` remote return `None`.

```mermaid
flowchart TD
    Repo["Repository path"] --> Open["Open Git repository"]
    Open --> Clean{{"Worktree clean?"}}
    Clean -->|"no and not forced"| Stop["Raise RepositoryError"]
    Clean -->|"yes or forced"| Branch["Create documentation branch"]
    Branch --> Generate["Generate documentation"]
    Generate --> Stage["Stage output directory"]
    Stage --> Commit["Commit documentation"]
    Commit --> Compare["Build optional GitHub compare URL"]
```

The branch operation intentionally protects unrelated uncommitted work by default. Callers that explicitly use `force=True` accept responsibility for creating a branch from the current worktree state.

## Static HTML Viewer

### HTMLGenerator

`HTMLGenerator` produces a self-contained viewer page from the packaged `github_pages/viewer_template.html` template. It can receive module-tree and metadata objects directly or load them from a documentation directory.

`load_module_tree()` reads `module_tree.json`. If the file is absent, it returns a minimal Overview tree so the viewer can still render. Invalid or unreadable module-tree data raises `FileSystemError`. `load_metadata()` reads `metadata.json`; metadata is optional, so missing or invalid metadata returns `None`.

`generate()` performs these steps:

1. Auto-loads module tree and metadata from `docs_dir` when callers have not supplied them.
2. Loads and validates the viewer template path.
3. Builds an informational panel from generation metadata, including model, date, short commit identifier, component count, and maximum depth when available.
4. Escapes the document title before inserting it into the template.
5. Embeds configuration, module-tree, and metadata JSON into template placeholders.
6. Adds a repository link when a repository URL is available.
7. Calculates a relative documentation base path when the viewer output is outside the documentation directory.
8. Creates the destination directory and writes the final HTML file with safe file utilities.

The informational panel is deliberately tolerant of incomplete metadata. Timestamp parsing and optional fields are ignored when malformed or absent, allowing the viewer to remain usable even when metadata was produced by an older generator.

`detect_repository_info()` uses GitPython to derive a repository name, normalize an SSH GitHub remote to HTTPS, and compute the conventional GitHub Pages URL. Repository detection is best effort and returns `None` values when the path is not readable as a Git repository.

## End-to-End Data Flow

```mermaid
flowchart LR
    Repository["Source repository"] --> Git["GitManager"]
    Repository --> Generator["CLIDocumentationGenerator"]
    ConfigFile["config.json"] --> ConfigManager["ConfigManager"]
    Keyring["System keyring"] --> ConfigManager
    ConfigManager --> Generator
    Generator --> Graph["Dependency graph"]
    Graph --> Tree["Module tree"]
    Tree --> Docs["Markdown documentation"]
    Docs --> Metadata["metadata.json"]
    Tree --> Viewer["HTMLGenerator"]
    Metadata --> Viewer
    Viewer --> Index["index.html"]
    Docs --> Git
    Index --> Git
```

## Error Handling and Operational Considerations

- Configuration parsing and file access errors are represented as `ConfigurationError` or `FileSystemError` rather than leaking low-level exceptions to CLI callers.
- Missing keyring support is detectable through `keyring_available`. Loading can continue without credentials, but `is_configured()` remains false until all required keys are available.
- Repository errors are reported as `RepositoryError`, including actionable guidance for initializing a repository or cleaning the worktree.
- Backend generation errors are normalized to `APIError` with operation-specific messages.
- HTML metadata is optional and non-critical; the viewer can render with a fallback module tree and no information panel.
- Backend logging is reconfigured for each CLI generator instance. Because existing handlers are cleared and propagation is disabled, embedding applications should account for this logger ownership behavior.
- Generated file tracking is based on files directly present in the output directory at collection time. Nested outputs should be considered separately by callers if they need a complete recursive inventory.

## Source Components

- [`CLIDocumentationGenerator`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/cli/adapters/doc_generator.py) — CLI generation adapter and lifecycle coordinator.
- [`ConfigManager`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/cli/config_manager.py) — configuration and credential persistence.
- [`GitManager`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/cli/git_manager.py) — Git repository and branch operations.
- [`HTMLGenerator`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/cli/html_generator.py) — static documentation viewer generation.

## Summary

Cli Core provides the operational shell around CodeWiki's backend documentation pipeline. It keeps credentials out of the configuration file, translates user-facing settings into backend configuration, makes long-running generation observable through progress and job state, optionally produces a browsable static viewer, and integrates generated artifacts with a controlled Git branch and commit workflow.
