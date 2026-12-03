# CodeWiki Documentation

Welcome to the documentation for CodeWiki.

CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository path or a GitHub repository URL, analyzes the repository's structure and dependency graph, clusters related code into modules, and produces hierarchical, AI-generated Markdown documentation.

## 📚 Table of Contents

### Getting Started
- [Introduction](./getting-started/introduction.md) — CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository path or a GitHub repository URL, analyzes the repository structure.
- [Prerequisites](./getting-started/prerequisites.md) — Before you install or run CodeWiki, confirm your machine and accounts meet the requirements below.
- [Quick Start](./getting-started/quick-start.md) — CodeWiki transforms a code repository into hierarchical, AI-generated Markdown documentation. It analyzes a repository's structure and call graph, clusters related code into modules.
- [First Steps](./getting-started/first-steps.md) — See exactly what the CLI would generate before committing to a full run.

**How-to guides:**
- [How to Configure the CodeWiki CLI](./getting-started/how-to/configure-the-codewiki-cli.md) — Sets up the `codewiki` command-line tool's API credentials and model settings.
- [How to Generate Documentation for a Repository Using the CodeWiki CLI](./getting-started/how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md) — Runs the `codewiki generate` command against a code repository to produce hierarchical Markdown documentation.
- [How to Run CodeWiki with Docker Compose](./getting-started/how-to/run-codewiki-with-docker-compose.md) — Builds and starts the CodeWiki web application in a container using Docker Compose.
- [How to Run the CodeWiki Web App Locally](./getting-started/how-to/run-the-codewiki-web-app-locally.md) — Starts the CodeWiki web application on your own machine and submits a GitHub repository through its web form.

### Development
- [Development Overview](./development/README.md) — The hub for everyone contributing code, tests, or documentation changes to CodeWiki.
- [Architecture Overview](./development/architecture/README.md) — CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository or GitHub URL, analyzes its structure and dependencies.
- [Contributing Guidelines](./development/contributing/guidelines.md) — CodeWiki clones a repository, builds a language-independent dependency graph, clusters related code, and generates documentation.
- [Security](./development/security/README.md) — Describes the security-relevant patterns implemented in CodeWiki: how the CLI and backend handle secrets, how repository access is constrained.
- [Development Environment Setup](./development/setup/environment.md) — Environment setup for contributors.
- [Local Development](./development/setup/local-development.md) — Verbose progress and debug logging and local workflow notes.
- [Testing](./development/testing/README.md) — CodeWiki's test suite is a mix of standalone, root-level integration scripts (`test_*.py`) that exercise the clustering and FQDN-normalization pipeline.

### Reference

Reference docs are in `./reference/architecture/`. These are generated directly from source-code analysis and are the ground truth for architecture, features, and component behavior.

- [CodeWiki Overview](./reference/architecture/README.md) — CodeWiki is a Python-based repository analysis and documentation-generation system.
- [Ecosystem](./reference/architecture/ecosystem.md) — How CodeWiki relates to the wider repository graph.
- [Agent Orchestration](./reference/architecture/agent-orchestration/agent-orchestration.md) — Coordinates the per-module documentation pipeline, selecting an AI agent configuration from module complexity.
- [Agent Tools](./reference/architecture/agent-tools/agent-tools.md) — Runtime capabilities that documentation-writing agents use to inspect repository code and access cross-repository code intelligence.
- [Cli Core](./reference/architecture/cli-core/cli-core.md) — The command-line integration layer for CodeWiki, turning repository analysis and documentation generation into an operable CLI workflow.
- [Cli Models](./reference/architecture/cli-models/cli-models.md) — Data contracts used by the CodeWiki command-line workflow, separating persistent configuration from an individual documentation run.
- [Cli Utils](./reference/architecture/cli-utils/cli-utils.md) — The terminal-facing observability layer for CodeWiki's command-line workflows.
  - [Cli Utils — Logging](./reference/architecture/cli-utils/cli-utils/logging/logging.md) — Defines `CLILogger`, the `quiet_third_party_loggers` policy, and logger creation.
  - [Cli Utils — Progress](./reference/architecture/cli-utils/cli-utils/progress/progress.md) — Weighted pipeline progress through `ProgressTracker` and module-count progress tracking.
  - [Logging](./reference/architecture/cli-utils/logging.md) — The command-line output abstraction used by CodeWiki CLI workflows.
  - [Progress](./reference/architecture/cli-utils/progress.md) — Terminal feedback for long-running CodeWiki CLI workflows.
- [Core Config](./reference/architecture/core-config/core-config.md) — The central runtime configuration model for CodeWiki, gathering repository and output paths, documentation-depth limits, and model settings.
- [Dependency Analysis Core](./reference/architecture/dependency-analysis-core/dependency-analysis-core.md) — The repository-intelligence layer of CodeWiki, turning a local checkout or GitHub repository into a filtered file tree.
- [Dependency Analyzer Logging](./reference/architecture/dependency-analyzer-logging/dependency-analyzer-logging.md) — Terminal-oriented logging configuration for CodeWiki, centered on `ColoredFormatter`.
- [Dependency Analyzer Utils](./reference/architecture/dependency-analyzer-utils/dependency-analyzer-utils.md) — Data contracts and assembly pipeline that turn a repository's source code into a validated, persisted dependency representation.
- [Dependency Analyzers](./reference/architecture/dependency-analyzers/dependency-analyzers.md) — Converts source files into a language-independent dependency representation.
  - [JavaScript and TypeScript Analyzers](./reference/architecture/dependency-analyzers/javascript-typescript-analyzers.md) — Parses JavaScript and TypeScript source files with Tree-sitter into dependency-graph data.
  - [Managed Language Analyzers](./reference/architecture/dependency-analyzers/managed-language-analyzers.md) — Extracts structural components and dependency relationships from C# and Java source files.
  - [Native Language Analyzers](./reference/architecture/dependency-analyzers/native-language-analyzers.md) — Tree-sitter-based dependency extraction for C and C++ source files.
  - [PHP Analyzer](./reference/architecture/dependency-analyzers/php-analyzer.md) — Parses PHP source files with Tree-sitter into CodeWiki's language-independent model.
  - [Python Analyzer](./reference/architecture/dependency-analyzers/python-analyzer.md) — Extracts a repository-local dependency graph from Python source code using the built-in AST module.
  - [Scripting Language Analyzers](./reference/architecture/dependency-analyzers/scripting-language-analyzers.md) — Converts Python, JavaScript, TypeScript, and PHP source into the shared dependency-analysis model.
- [Documentation Generation](./reference/architecture/documentation-generation/documentation-generation.md) — Orchestrates the production of repository documentation from a dependency graph, clustered module tree, and source components.
- [Frontend Background and Cache](./reference/architecture/frontend-background-and-cache/frontend-background-and-cache.md) — Coordinates asynchronous documentation-generation jobs and persists generated results for reuse.
  - [Background Worker](./reference/architecture/frontend-background-and-cache/background_worker.md) — Runs repository documentation-generation jobs outside the web request path, maintaining an in-memory job registry.
  - [Cache Manager](./reference/architecture/frontend-background-and-cache/cache_manager.md) — Persistent, repository-keyed caching for generated documentation with a JSON index on disk.
- [Frontend Config](./reference/architecture/frontend-config/frontend-config.md) — Centralizes runtime defaults and filesystem setup for the CodeWiki web application via `WebAppConfig`.
- [Frontend Github Processing](./reference/architecture/frontend-github-processing/frontend-github-processing.md) — The web application's repository-ingestion boundary for GitHub repositories, via `GitHubRepoProcessor`.
- [Frontend Models](./reference/architecture/frontend-models/frontend-models.md) — Data contracts used by the CodeWiki web application when accepting repository submissions and tracking documentation-generation state.
- [Frontend Routes](./reference/architecture/frontend-routes/frontend-routes.md) — The HTTP boundary for CodeWiki's web application, rendering the repository submission page and queuing documentation jobs.
- [Frontend Template Utils](./reference/architecture/frontend-template-utils/frontend-template-utils.md) — The small rendering layer used by CodeWiki's web interface, wrapping Jinja2 around in-memory template strings.
- [Llm Services](./reference/architecture/llm-services/llm-services.md) — Centralizes model construction and direct LLM requests for CodeWiki, translating configuration into provider clients.
- [Shared Utils](./reference/architecture/shared-utils/shared-utils.md) — File-system persistence primitives used by CodeWiki's backend and web application, centered on `FileManager`.

### Diagrams

Visual documentation - View Mermaid diagrams in: `./diagrams/architecture/`

These `.mmd` files cover every module above (agent orchestration, agent tools, CLI core/models/utils, core config, dependency analysis core, dependency analyzer logging/utils, dependency analyzers and their per-language breakdowns, documentation generation, frontend background/cache, frontend config, frontend GitHub processing, frontend models, frontend routes, frontend template utils, LLM services, logging, progress, and shared utils), many with multiple numbered variants per module for deeper detail.

## 📖 Quick Links
- [Project README](../README.md) - Main project README
- [Contributing](../CONTRIBUTING.md) - How to contribute
- [License](../LICENSE.md) - License information

---
*Documentation generated by [🦩 Flamingo Code Documentation](https://flamingo.run)*
