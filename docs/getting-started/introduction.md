# Introduction

## What Is CodeWiki

CodeWiki is a Python-based repository analysis and documentation-generation system. It accepts a local repository path or a GitHub repository URL, analyzes the codebase's structure and dependencies, builds a language-independent component graph, and uses configurable AI agents to generate hierarchical Markdown documentation automatically.

CodeWiki supports two complementary workflows:

- **A command-line workflow** (`codewiki` CLI) for generating documentation locally, committing it to a Git branch, and optionally publishing a static HTML viewer.
- **A web application** for submitting GitHub repository URLs through a browser, tracking background generation jobs, caching results, and viewing the generated Markdown output.

Under the hood, CodeWiki parses source code with Python's AST module and Tree-sitter grammars, builds a dependency graph of components and call relationships, clusters that graph into a documentation hierarchy, and hands each module to an AI agent (built on `pydantic-ai`) that writes the corresponding Markdown page. Agents can call tools that read source files, edit the documentation workspace, generate sub-module pages, and optionally query a remote code-intelligence hub for cross-repository context.

## Key Features And Benefits

| Feature | Benefit |
| --- | --- |
| Multi-language dependency analysis | Analyzers exist for Python, JavaScript, TypeScript, Java, C, C++, C#, and PHP, so polyglot repositories can be documented from one tool. |
| Language-independent component graph | Files, functions, and components are normalized into a single graph so documentation reflects real call and dependency relationships, not just folder structure. |
| Hierarchical module clustering | Related components are grouped into leaf modules, parent modules, and a repository-level overview, producing a navigable documentation tree instead of one flat file. |
| AI agent orchestration with retries and fallback models | Documentation agents are chosen by module complexity, run with request limits, and retried only on transient provider failures (connection errors, rate limits, timeouts), keeping generation resilient. |
| CLI and Web interfaces | Use the `codewiki` CLI for local, scriptable generation, or the FastAPI-based web app for browser-driven submissions with job tracking and caching. |
| Git integration | The CLI can create a timestamped documentation branch, commit generated output, and derive a GitHub compare URL. |
| Static HTML viewer | The CLI can produce a self-contained `index.html` viewer embedding the module tree and metadata, suitable for local viewing or GitHub Pages. |
| Mermaid diagram validation | Generated Markdown containing Mermaid diagrams is validated during editing, with a bounded retry loop to catch malformed diagrams. |
| Idempotent regeneration | Existing overview and module files are detected so re-running generation skips already-produced pages instead of repeating work. |

## Target Audience

CodeWiki is intended for:

- **Developers and maintainers** who want up-to-date, AI-generated architecture and module documentation for a codebase without writing it by hand.
- **Platform and DevOps engineers** who want to integrate documentation generation into a CI/CD or branch-based workflow using the CLI's Git integration.
- **Teams evaluating or onboarding to a repository** who want a web interface to submit a GitHub URL and browse generated documentation without a local setup.
- **Contributors extending CodeWiki itself**, such as adding a new language analyzer, a new agent tool, or a new documentation provider integration.

## Quick Overview

CodeWiki's generation flow moves from repository intake through dependency analysis, module clustering, AI-agent documentation generation, and output delivery (Markdown, optional static HTML, and optional Git commits).

```mermaid
flowchart TD
    User["CLI User or Web Browser"] --> Entry["CLI and Web Routes"]
    Entry --> Config["Core Configuration"]
    Entry --> GitHub["GitHub Repository Processing"]
    Entry --> Worker["Background Worker"]
    Entry --> Generator["CLI Documentation Generator"]

    GitHub --> Repository["Local Repository Checkout"]
    Worker --> Repository
    Generator --> Repository

    Repository --> Analysis["Analysis Service"]
    Analysis --> Structure["Repository Structure Analysis"]
    Analysis --> CallGraph["Call Graph Analysis"]
    Structure --> Graph["Dependency Graph"]
    CallGraph --> Graph
    Graph --> Clustering["Module Clustering and Tree Construction"]

    Clustering --> Docs["Documentation Generation"]
    Docs --> Orchestrator["Agent Orchestration"]
    Orchestrator --> Tools["Agent Tools"]
    Orchestrator --> LLM["LLM Services"]
    Tools --> Workspace["Documentation Workspace"]
    LLM --> Workspace

    Workspace --> Output["Hierarchical Markdown Output"]
    Output --> Cache["Documentation Cache"]
    Output --> Viewer["HTML Viewer and Web Responses"]
    Output --> Git["Git Branches and Commits"]
```

At a glance:

1. A user submits a repository through the CLI (`codewiki generate`) or the web app's form.
2. Core configuration (`codewiki/src/config.py`) assembles provider settings, model limits, output paths, and agent instructions.
3. GitHub processing or local-path handling prepares a repository checkout.
4. Dependency analysis walks the repository, running language-specific analyzers to build a component and call graph.
5. Module clustering groups components into a hierarchical module tree.
6. Agent orchestration runs documentation agents per module, using agent tools to read code and write Markdown.
7. The result is written as hierarchical Markdown, optionally cached, optionally rendered as a static HTML viewer, and optionally committed to a Git branch.

CodeWiki currently has no recorded upstream dependencies on, or downstream consumers from, other repositories in the organization's tracked ecosystem graph — it operates as a standalone Python tool and service.

## Core Modules At A Glance

- **CLI Core** (`codewiki/cli`) — coordinates command-line generation, configuration persistence, Git operations, and static HTML viewer creation.
- **CLI Models** (`codewiki/cli/models`) — typed data contracts for configuration and documentation jobs.
- **CLI Utils** (`codewiki/cli/utils`) — terminal logging and progress reporting.
- **Core Configuration** (`codewiki/src/config.py`) — the validated `Config` object shared across CLI, web, analysis, orchestration, and generation workflows.
- **Dependency Analysis** (`codewiki/src/be/dependency_analyzer`) — repository inspection, language-specific parsing, and dependency-graph construction.
- **Agent Orchestration** (`codewiki/src/be/agent_orchestrator.py`) — selects and runs documentation agents per module, with retries and usage limits.
- **Agent Tools** (`codewiki/src/be/agent_tools`) — repository inspection, documentation editing, and optional code-graph integration used by agents.
- **Documentation Generation** (`codewiki/src/be/documentation_generator.py`) — orchestrates graph loading, module ordering, and hierarchical Markdown output.
- **LLM Services** (`codewiki/src/be/llm_services.py`) — builds provider clients and agent models for Anthropic and OpenAI-compatible protocols.
- **Frontend Routes and Models** (`codewiki/src/fe`) — the web API boundary, job status, caching, and documentation viewing for the web application.

## Getting Started From Here

To start working with CodeWiki, continue with the other getting-started documents:

- [Prerequisites](./prerequisites.md) for what needs to be installed before setup.
- [Quick Start](./quick-start.md) for the fastest path to generating documentation.
- [First Steps](./first-steps.md) for a guided walkthrough after installation.
- [Run CodeWiki with Docker Compose](./how-to/run-codewiki-with-docker-compose.md) for the container-based setup method, using `docker/docker-compose.yml`.
- [Run the CodeWiki Web App Locally](./how-to/run-the-codewiki-web-app-locally.md) for running the FastAPI-based web application directly.
- [Configure the CodeWiki CLI](./how-to/configure-the-codewiki-cli.md) for setting up CLI configuration and provider credentials.
- [Generate Documentation for a Repository Using the CodeWiki CLI](./how-to/generate-documentation-for-a-repository-using-the-codewiki-cli.md) for the end-to-end CLI generation flow.

For deeper technical material, the [Development](../development/README.md) section covers [environment setup](../development/setup/environment.md), [local development](../development/setup/local-development.md), [architecture](../development/architecture/README.md), [testing](../development/testing/README.md), [security](../development/security/README.md), and [contributing guidelines](../development/contributing/guidelines.md). The [Architecture Reference](../reference/architecture/README.md) and [Ecosystem Reference](../reference/architecture/ecosystem.md) document the internal module structure in detail.

## Community

This project does not use GitHub Issues or GitHub Discussions for community interaction. Questions, discussion, and support happen in the OpenMSP Slack community.

## License

This repository is licensed under **The Flamingo AI Unified License v1.0**, as stated in `LICENSE.md`. The license covers all Flamingo AI contributions in this codebase; any upstream third-party components retain their own original licenses as noted in that file's appendix.
