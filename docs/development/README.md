# Development

## Overview

This section is the hub for everyone contributing code, tests, or documentation changes to CodeWiki — the Python-based repository analysis and documentation-generation system behind the OpenFrame and Flamingo documentation pipeline. CodeWiki clones or reads a local repository, runs language-aware dependency analysis to build a component graph, clusters that graph into a module hierarchy, and drives LLM-backed agents to write hierarchical Markdown documentation. It ships both a CLI (`codewiki` entry point, see `pyproject.toml`) and a web application (`codewiki/src/fe`, launched via `codewiki/run_web_app.py`).

The Development docs describe how to set up a working environment, understand the codebase's architecture, run the test suite, follow contribution conventions, and apply security practices when working on the analyzers, agent tools, and web routes. Use this page to find the right doc quickly rather than searching the repository tree.

> According to the repository's ecosystem graph, CodeWiki currently publishes no artifact consumed by another indexed repository, and none are recorded as depending on it. Coverage is partial, so this does not prove no consumer exists — it only reflects what the graph currently indexes.

## What Lives Here

The development documentation set covers the full inner loop of working on this codebase:

| Area | What It Covers |
|---|---|
| Environment Setup | Installing CodeWiki's Python toolchain and dependencies for local work |
| Local Development | Running the CLI and web app against a working checkout, with Docker Compose as an alternative |
| Architecture | How the CLI, analysis engine, agent orchestration, and web layer fit together |
| Testing | How the test suite is organized and executed |
| Security | Practices relevant to repository cloning, credential handling, and agent tool execution |
| Contributing | Conventions for submitting changes |

## Quick Navigation

Use this table to jump directly to the doc that matches what you are trying to do.

| If You Want To... | Go To |
|---|---|
| Install dependencies and prepare your machine | [Environment Setup](./setup/environment.md) |
| Run CodeWiki locally (CLI or web app) during development | [Local Development](./setup/local-development.md) |
| Understand how modules relate to each other | [Architecture Overview](./architecture/README.md) |
| Run or write tests | [Testing](./testing/README.md) |
| Follow secure coding and handling practices | [Security](./security/README.md) |
| Learn the contribution workflow and code conventions | [Contributing Guidelines](./contributing/guidelines.md) |
| See first-time setup before diving into development | [Prerequisites](../getting-started/prerequisites.md), [Quick Start](../getting-started/quick-start.md), [First Steps](../getting-started/first-steps.md) |
| Get a plain-language introduction to the project | [Introduction](../getting-started/introduction.md) |
| Generate documentation for a repository with the CodeWiki CLI | [How to Generate Documentation for a Repository Using the CodeWiki CLI](../getting-started/how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md) |
| Configure the CodeWiki CLI | [How to Configure the CodeWiki CLI](../getting-started/how-to/configure-the-codewiki-cli.md) |
| Run CodeWiki with Docker Compose | [How to Run CodeWiki with Docker Compose](../getting-started/how-to/run-codewiki-with-docker-compose.md) |
| Run the CodeWiki web app locally | [How to Run the CodeWiki Web App Locally](../getting-started/how-to/run-the-codewiki-web-app-locally.md) |
| Dive into the full component-level architecture reference | [Architecture Reference](../reference/architecture/README.md), [Ecosystem](../reference/architecture/ecosystem.md) |

## Development Docs in This Section

- [Environment Setup](./setup/environment.md) — tooling, Python version, and dependency installation.
- [Local Development](./setup/local-development.md) — running the CLI and web application day to day.
- [Architecture Overview](./architecture/README.md) — module boundaries and how they interact during a documentation run.
- [Testing](./testing/README.md) — test layout and how to execute it.
- [Security](./security/README.md) — handling of cloned repositories, credentials, and agent tool sandboxing.
- [Contributing Guidelines](./contributing/guidelines.md) — how to propose and submit changes.

## How the Pieces Fit Together

CodeWiki's own architecture is the backdrop for most development work. At a high level, a documentation run flows from an entry point (CLI command or web route), through configuration, repository preparation, dependency analysis, clustering, and agent-driven generation, down to a Markdown (and optionally HTML) output. The [Architecture Overview](./architecture/README.md) doc and the deeper [Architecture Reference](../reference/architecture/README.md) describe this in detail, including the roles of:

- CLI Core (`codewiki/cli`) — the `codewiki` command, configuration persistence, Git operations, and the static HTML viewer.
- Core Configuration (`codewiki/src/config.py`) — the validated settings object shared across the CLI, web app, analysis, orchestration, and generation code.
- Dependency Analysis (`codewiki/src/be/dependency_analyzer`) — language-specific analyzers (Python AST plus Tree-sitter for JavaScript, TypeScript, PHP, C, C++, C#, Java) that build a language-independent dependency graph.
- Agent Orchestration (`codewiki/src/be/agent_orchestrator.py`) and Agent Tools (`codewiki/src/be/agent_tools`) — the LLM-driven generation loop that reads repository context and writes documentation files.
- Frontend (`codewiki/src/fe`) — the web API (`routes.py`), background job execution (`background_worker.py`), caching (`cache_manager.py`), and GitHub repository intake (`github_processor.py`).

```mermaid
flowchart TD
    Dev["Developer"] --> Setup["Environment Setup"]
    Setup --> LocalDev["Local Development"]
    LocalDev --> Arch["Architecture Overview"]
    Arch --> Testing["Testing"]
    Testing --> Security["Security"]
    Security --> Contributing["Contributing Guidelines"]
```

## Before You Start

New contributors should first work through the Getting Started material — [Introduction](../getting-started/introduction.md), [Prerequisites](../getting-started/prerequisites.md), and [Quick Start](../getting-started/quick-start.md) — to get a working CodeWiki instance, then return here for environment setup and architecture detail before making changes. The repository is built around Python 3.12 (see `pyproject.toml`'s `requires-python`), with dependency pins tracked in both `pyproject.toml` and `requirements.txt`; the [Environment Setup](./setup/environment.md) doc is the authoritative place for installation steps.
