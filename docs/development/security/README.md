
# Security

This document describes the security-relevant patterns implemented in CodeWiki: how the CLI and backend handle secrets, how repository access is constrained during dependency analysis, how LLM responses are validated before being trusted, and what to check in code review. CodeWiki is a Python-based repository analysis and documentation-generation tool (see `../../reference/architecture/README.md`), so its attack surface is different from a typical multi-tenant web application: the main risks are path traversal while reading arbitrary cloned repositories, injection through untrusted LLM output, and leakage of API keys and hub secrets.

> This repository publishes no artifact consumed by another repository in the code graph (confirmed via `get_repo_ecosystem`, coverage: partial). Treat the guidance below as internal hardening for CodeWiki's own CLI, web app, and documentation-generation pipeline, not as a multi-service authentication boundary.

## Table Of Contents

- [Security Model Overview](#security-model-overview)
- [Authentication And Authorization Patterns](#authentication-and-authorization-patterns)
- [Data Encryption And Secure Storage](#data-encryption-and-secure-storage)
- [Input Validation And Sanitization](#input-validation-and-sanitization)
- [Common Security Vulnerabilities And Mitigations](#common-security-vulnerabilities-and-mitigations)
- [Security Testing And Code Review Guidelines](#security-testing-and-code-review-guidelines)
- [Environment Variables And Secrets Management](#environment-variables-and-secrets-management)

## Security Model Overview

CodeWiki's security-relevant surface area falls into three categories:

1. **Repository file access** — the dependency analyzer walks an arbitrary cloned or local repository and reads its files. This must stay confined to the repository root and must not follow symlinks out of it.
2. **Outbound calls to the Flamingo hub** — the agent-tools layer (`codewiki/src/be/agent_tools/code_graph.py`) talks to an external code-graph service using a bearer secret read from the environment.
3. **LLM-produced content** — module clustering and documentation generation consume JSON and Markdown produced by a language model, which is untrusted input and must be parsed defensively, not executed.

```mermaid
flowchart TD
    Repo["Cloned or Local Repository"] --> Analyzer["Dependency Analyzer"]
    Analyzer --> SafePath["assert_safe_path / safe_open_text"]
    Analyzer --> Graph["Dependency Graph"]
    Graph --> Cluster["Module Clustering"]
    LLM["LLM Provider Response"] --> Cluster
    Cluster --> Validation["validate_components_before_clustering / validate_graph_completeness"]
    Validation --> Docs["Documentation Generation"]
    Docs --> Editor["str_replace_editor"]
    Editor --> Workspace["Documentation Workspace"]
    AgentTools["Agent Tools"] --> Hub["Flamingo Code Graph Hub"]
    Hub --> AgentTools
```

## Authentication And Authorization Patterns

CodeWiki itself does not implement a user-facing login or role system in the material reviewed here. Instead, "authentication" in this codebase means validating credentials supplied to outbound integrations, and "authorization" means constraining what a given component of the pipeline is allowed to touch.

### Outbound Hub Authentication

The agent-tools code-graph integration (`codewiki/src/be/agent_tools/code_graph.py`) reads hub connection settings through `read_hub_settings()`, which requires three environment values: `HUB_BASE_URL`, `WEBHOOK_SECRET`, and `GITHUB_REPOSITORY`. All three are mandatory — if any is missing, graph-tool integration is disabled rather than allowed to run unauthenticated. The resolved settings object supplies a Bearer authorization header and a JSON `Accept` header used for both the tool-catalog request and subsequent tool invocations.

`read_hub_settings()` is called from `code_graph_tools()` (same file) and from `load_upstream_components()` in `codewiki/src/be/dependency_analyzer/upstream_components.py`, so both code paths that reach the hub go through the same settings validation rather than each constructing its own request.

A key rule enforced here: the hub base URL must use HTTPS. HTTP is accepted only when the host is a loopback address (`localhost` or `127.0.0.1`), matching the equivalent check in `validate_url()` in `codewiki/cli/utils/validation.py`. Never relax this to allow plain HTTP against a non-loopback hub endpoint — that would transmit the bearer secret in cleartext.

### Authorization Inside The Documentation Workspace

Authorization in CodeWiki is primarily about **workspace scoping**, not user roles. The `str_replace_editor` tool (described in `../../reference/architecture/agent-tools/agent-tools.md`) enforces a strict split:

| Workspace | Allowed Commands | Rationale |
| --- | --- | --- |
| `repo` (the analyzed repository) | `view` only | The agent must never modify the user's source code. |
| `docs` (the generated documentation tree) | `view`, `create`, `str_replace`, `insert`, `undo_edit` | This is the only area the agent is authorized to write. |

A leading slash on an agent-supplied path is stripped before the selected workspace root is joined to the requested path, which prevents an absolute-looking path from escaping the configured base directory. Any code change to `EditTool` must preserve this join-and-validate order; joining an unstripped absolute path to a base directory can silently discard the base and write outside the workspace.

### Tool-Name Isolation

Because the hub returns a dynamic catalog of tools, `code_graph.py` explicitly refuses to register a hub-provided tool whose name collides with a local tool name (`read_code_components`, `str_replace_editor`, `generate_sub_module_documentation`). This is an authorization boundary at the tool level: a remote, less-trusted source cannot override a trusted local capability. Preserve this check if you add new local tool names — add them to the same exclusion set.

```mermaid
sequenceDiagram
    participant Agent as Documentation Agent
    participant Editor as str_replace_editor
    participant Repo as Repository Workspace
    participant Docs as Documentation Workspace
    Agent->>Editor: view(repo, path)
    Editor->>Repo: read-only access
    Agent->>Editor: create/str_replace(docs, path)
    Editor->>Docs: write access
    Note over Editor: repo workspace never accepts create, str_replace, insert, or undo_edit
```

## Data Encryption And Secure Storage

No database, credential vault, or at-rest encryption layer is present in the material reviewed for this repository. CodeWiki's "storage" is the local filesystem: generated documentation, cached results, and configuration files.

- **Transport encryption**: enforced for the hub integration via the HTTPS-unless-loopback rule in `read_hub_settings()` and mirrored by `validate_url()`'s `require_https` parameter in `codewiki/cli/utils/validation.py`. Any new outbound integration should reuse this pattern rather than invent a separate URL check.
- **Credential storage**: CLI configuration is persisted by `ConfigManager` (`codewiki/cli/config_manager.py`) and surfaced through the `config` command group (`codewiki/cli/commands/config.py`). When displaying a stored API key back to the user, use `mask_api_key()` from `codewiki/cli/utils/validation.py`, which reveals only the first and last few characters (for example `sk-1...5678`) instead of the full key. Never print a full API key to logs or terminal output.
- **No plaintext secrets in generated docs**: because documentation generation reads real repository content and can call an LLM, review generated Markdown before publishing if the source repository might contain embedded secrets in code comments or sample configuration — CodeWiki does not scan for or redact secrets in source content itself.

> There is no field-level or file-level encryption implemented in this repository. If a deployment requires encryption at rest for cached documentation or configuration, that must be provided by the surrounding infrastructure (filesystem, disk, or Docker volume), not by CodeWiki code.

## Input Validation And Sanitization

CodeWiki validates three broad categories of input: CLI/configuration input, repository paths, and LLM-produced structured data. Each has a dedicated helper module.

### CLI And Configuration Validation

`codewiki/cli/utils/validation.py` centralizes checks used before a value is trusted:

- `validate_url(url, require_https=False, allow_localhost=True)` — parses the URL, requires a scheme and hostname, and when `require_https=True` rejects non-HTTPS URLs unless the hostname is `localhost`, `127.0.0.1`, or `::1`.
- `validate_api_key(api_key, min_length=10)` — rejects empty or too-short keys before they are stored or used.
- `validate_model_name(model)` — rejects empty model names.
- `validate_output_directory(path)` — resolves the path and rejects it if it exists but is not a directory.
- `validate_repository_path(path)` — resolves the path and rejects it if it does not exist or is not a directory.
- `mask_api_key(api_key, visible_chars=4)` — safe-for-display masking, described above.

`codewiki/cli/utils/repo_validator.py` builds on these primitives: `validate_repository()` confirms the repository contains at least one supported source file (from a fixed `SUPPORTED_EXTENSIONS` set covering Python, Java, JavaScript/TypeScript, C/C++, C#, and PHP) before analysis starts, and raises `RepositoryError` with actionable guidance otherwise. `check_writable_output()` verifies the output directory — or its parent, if the directory does not yet exist — is writable, raising `RepositoryError` with the `chmod` remediation command if not.

When adding a new CLI flag or configuration field, route it through one of these existing validators (or add a parallel one in the same module) rather than trusting raw `argparse`/Click input directly.

### Repository File Access Validation

`codewiki/src/be/dependency_analyzer/utils/security.py` is the module responsible for safe file access while analyzing a cloned repository. It implements two protections:

- **Path confinement**: `_inside(base, target)` resolves both paths and checks that the target is relative to the base directory (using `Path.is_relative_to` on Python 3.9+, with a string-prefix fallback for older versions).
- **Symlink rejection**: `assert_safe_path(base_dir, target)` raises `PermissionError` if `target.is_symlink()` is true, and separately raises `PermissionError` if the target resolves outside `base_dir`.

`safe_open_text(base_dir, target, encoding="utf-8")` is the enforced read path: it calls `assert_safe_path()` first, then opens the file with `os.O_RDONLY | os.O_NOFOLLOW` (when `O_NOFOLLOW` is available on the platform) so that even a symlink created after the check cannot be followed (a TOCTOU-resistant open). According to the code graph, `safe_open_text` calls `assert_safe_path` internally (`codewiki/src/be/dependency_analyzer/utils/security.py:29`), and `AnalysisService` (`codewiki/src/be/dependency_analyzer/analysis/analysis_service.py:273`) calls `assert_safe_path` directly as well — so both the generic safe-read helper and the analysis service itself enforce this boundary.

**Any new code path that reads a file from an analyzed repository must go through `safe_open_text` or call `assert_safe_path` first.** Reading a path with plain `open()` bypasses both the traversal check and the symlink protection.

```mermaid
flowchart LR
    Caller["Analyzer or Service"] --> Check{assert_safe_path}
    Check -->|"symlink"| Reject1["PermissionError: Symlink blocked"]
    Check -->|"escapes repo"| Reject2["PermissionError: Path escapes repo"]
    Check -->|"ok"| Open["os.open with O_NOFOLLOW"]
    Open --> Read["Read file contents"]
```

### LLM Output Validation

Module clustering and dependency-graph construction consume JSON produced by a language model. This output is untrusted: `codewiki/src/be/dependency_analyzer/validation.py` treats it accordingly.

- `validate_components_before_clustering(components, leaf_nodes)` is a **pre-flight check** run before clustering starts. It confirms every proposed leaf node actually exists in the extracted component set, logging each missing (hallucinated) reference. If `CODEWIKI_STRICT_MODE` is `true`, a mismatch raises `ValueError`; otherwise it logs and returns `False`, allowing the caller to decide how to proceed.
- `validate_graph_completeness(components, graph)` is a **post-build check**. It verifies every graph node exists as a component and every dependency edge points to a component that exists, reporting broken edges with source and target. Same `CODEWIKI_STRICT_MODE` behavior applies.
- `validate_determinism(components, graph)` produces a SHA-256 hash over a sorted, JSON-serialized representation of the graph, useful for confirming that repeated runs over the same input are reproducible.

Critically, module-tree parsing uses `json.loads()`, never `eval()` or `exec()`, on LLM responses — this is explicit in the test suite (`test_clustering_validation.py`), whose `simulate_validation()` function documents the exact logic: parse with `json.loads()` ("Parse JSON safely (no code execution)"), reject non-dict top-level structures, and then validate that every `components` entry is an integer within the valid `0..max_id` range. The test cases cover rejecting quoted integers (`"0"`), string class names (`"AuthService"`), mixed types, out-of-range IDs, negative IDs, and malformed JSON with a trailing comma — all of which must fail validation. **Never replace `json.loads()` with `eval()`, `exec()`, or `ast.literal_eval()` substitutes that could execute code paths beyond literal parsing** when handling LLM responses.

### Mermaid Diagram Validation

Because generated documentation is Markdown that can include Mermaid diagrams, `str_replace_editor` triggers `validate_mermaid_diagrams()` whenever a Markdown edit occurs (see `../../reference/architecture/agent-tools/agent-tools.md`). The registry tracks validation attempts per file and stops retrying after three failures, which prevents an agent from looping indefinitely trying to "fix" an invalid diagram and keeps generated documentation syntactically well-formed rather than silently broken.

## Common Security Vulnerabilities And Mitigations

| Vulnerability Class | Where It Could Occur | Mitigation In This Repository |
| --- | --- | --- |
| Path traversal | Reading files from a cloned/local repository during dependency analysis | `assert_safe_path()` resolves and confines paths to `base_dir` (`codewiki/src/be/dependency_analyzer/utils/security.py`) |
| Symlink escape (TOCTOU) | A symlink inside the repository pointing outside its root | `assert_safe_path()` rejects any `is_symlink()` target; `safe_open_text()` opens with `os.O_NOFOLLOW` |
| Insecure transport to external service | Hub API calls from `code_graph.py` | `read_hub_settings()` enforces HTTPS unless the host is `localhost`/`127.0.0.1`; mirrored by `validate_url(require_https=True)` |
| Arbitrary code execution from untrusted model output | Parsing LLM-generated module trees | `json.loads()` only, plus explicit type/range validation in `validate_components_before_clustering` and the clustering logic covered by `test_clustering_validation.py` |
| Hallucinated / missing references in generated graphs | LLM proposes leaf nodes or edges that don't correspond to real components | `validate_components_before_clustering()` and `validate_graph_completeness()` detect and (in strict mode) hard-fail on these |
| Credential leakage via terminal or logs | Displaying configured API keys back to the user | `mask_api_key()` in `codewiki/cli/utils/validation.py` shows only partial characters |
| Writing outside the intended output directory | CLI output path handling | `check_writable_output()` / `validate_output_directory()` validate directory existence and write permission before use |
| Agent overwriting source code | Documentation agent calling the editor tool | `str_replace_editor` restricts the `repo` workspace to `view` only; only the `docs` workspace accepts writes |
| Unbounded or runaway agent/documentation generation loop | Mermaid diagram repair, agent retries | Validation attempt counters capped at three; `AgentOrchestrator` applies a `UsageLimits` request cap (1,000) per module run and a narrow, bounded retry policy for only transient provider failures (see `../../reference/architecture/agent-orchestration/agent-orchestration.md`) |
| Ambiguous or incorrect file edits | `str_replace` matching multiple or zero locations in a file | `EditTool` refuses to apply the edit when the target text matches zero or more than once, instead of guessing |

### Note On Strict Mode

`CODEWIKI_STRICT_MODE` (read via `os.environ.get('CODEWIKI_STRICT_MODE', 'false')`) controls whether validation failures in `codewiki/src/be/dependency_analyzer/validation.py` raise a hard `ValueError` or only log and continue. Set this to `true` in CI or any pipeline run where a corrupted or hallucinated dependency graph must stop the build rather than silently propagate into generated documentation.

## Security Testing And Code Review Guidelines

### What To Check In Review

When reviewing a change that touches the areas below, verify the following before approving:

- **File access changes** in `codewiki/src/be/dependency_analyzer/` — does every new filesystem read go through `safe_open_text()` or call `assert_safe_path()` first? A direct `open()` call against a path derived from repository content is a regression.
- **New outbound HTTP calls** — do they validate the destination the same way `read_hub_settings()` does (HTTPS required, loopback exception only), and do they fail closed (disable the integration) rather than silently falling back to an unauthenticated or plaintext call?
- **New environment variables carrying secrets** — are they read once, in one place, and never logged or interpolated into an error message that could reach stdout/CI logs? `read_hub_settings()` is an example of reading all three required values (`HUB_BASE_URL`, `WEBHOOK_SECRET`, `GITHUB_REPOSITORY`) together, returning `None`/disabled rather than partially-configured state.
- **Changes to LLM-response parsing** in `cluster_modules.py`-style logic — confirm `json.loads()` is still used (never `eval`), and that component-ID type and range checks remain in place. The expected behavior is documented exhaustively in `test_clustering_validation.py`'s `test_cases` list; any change to clustering validation should keep that test file's invalid cases failing.
- **Any change to `EditTool`** (`str_replace_editor`) — confirm the `repo` workspace still rejects non-`view` commands, that path joining still strips a leading slash before resolving against the workspace root, and that unique-match semantics for `str_replace` are preserved.
- **New masking/display code for secrets** — reuse `mask_api_key()` rather than writing a new ad hoc truncation.

### Running The Existing Security-Relevant Tests

The repository root includes a standalone validation test script, `test_clustering_validation.py`, which exercises the JSON-parsing and component-ID validation logic with both valid and invalid inputs (quoted integers, string names, mixed types, out-of-range and negative IDs, and malformed JSON). Run it directly with Python to confirm clustering validation still rejects malformed or unsafe LLM output after a change:

```bash
python test_clustering_validation.py
```

The script prints a pass/fail summary and exits non-zero if any case regresses — treat a failing run the same as a failing unit test gate before merging changes to clustering or validation logic.

Other top-level scripts such as `test_clustering_debug.py`, `test_clustering_integration.py`, `test_clustering_real.py`, `test_fqdn_normalization.py`, and `test_module_disambiguation.py` cover adjacent clustering and normalization behavior; re-run the relevant one when your change touches dependency graph construction, even if it is not strictly a "security" test, since a broken graph can surface as a validation bypass. For the broader test strategy and how these scripts relate to the rest of the test suite, see `../testing/README.md`.

### Review Checklist Summary

- [ ] No raw `open()`/`Path.open()` on repository-derived paths — use `safe_open_text`.
- [ ] No `eval()`/`exec()` on LLM output — `json.loads()` plus explicit validation only.
- [ ] Outbound URLs validated for HTTPS (loopback exception only).
- [ ] Secrets never printed in full; use `mask_api_key()` for display.
- [ ] `repo` workspace stays read-only in `str_replace_editor`; only `docs` accepts writes.
- [ ] New environment-variable-backed secrets fail closed when missing, matching `read_hub_settings()`.
- [ ] `CODEWIKI_STRICT_MODE` behavior preserved for any new graph-validation function.

## Environment Variables And Secrets Management

CodeWiki reads secrets and endpoint configuration from environment variables rather than hardcoding them. The variables identified in the material reviewed are:

| Variable | Used By | Purpose |
| --- | --- | --- |
| `HUB_BASE_URL` | `read_hub_settings()` in `codewiki/src/be/agent_tools/code_graph.py` | Base URL of the Flamingo code-graph hub; must resolve to HTTPS unless the host is loopback |
| `WEBHOOK_SECRET` | `read_hub_settings()` | Bearer token used to authenticate hub tool-catalog and tool-invocation requests |
| `GITHUB_REPOSITORY` | `read_hub_settings()` | Repository identity sent with hub requests, scoping which tools are returned |
| `CODEWIKI_STRICT_MODE` | `codewiki/src/be/dependency_analyzer/validation.py` | When `true`, turns graph/component validation failures into hard errors (`ValueError`) instead of warnings |

All three hub-related variables are required together — `read_hub_settings()` disables the entire code-graph integration if any one of them is absent, rather than attempting a partially-configured or unauthenticated connection. When configuring a deployment or CI job that should use code-graph tools, set all three; when none are needed (for example, local documentation generation against a fully local repository), it is safe to leave them unset and CodeWiki will fall back to local-only tools.

API keys for LLM providers are handled through the CLI configuration path (`codewiki/cli/config_manager.py`, `codewiki/cli/commands/config.py`) and validated with `validate_api_key()` before being accepted. When these keys are echoed back to a user (for example, when displaying current configuration), the CLI must use `mask_api_key()` rather than printing them in full.

> Never commit `.env` files or configuration files containing `HUB_BASE_URL`, `WEBHOOK_SECRET`, raw LLM API keys, or `GITHUB_REPOSITORY` values to the repository. Supply them through your shell environment, CI secret store, or the Docker Compose environment configuration referenced by `docker/docker-compose.yml`, and consult `../setup/environment.md` for how local environment variables are organized in this repository.

### Practical Guidance

- Export hub-related variables only in environments where code-graph tool integration is intended; leaving them unset is the correct way to disable the feature, not a misconfiguration to work around.
- When adding a new integration that requires a secret, follow the `read_hub_settings()` pattern: read all required values together, validate URL scheme/host before use, and return a clearly "disabled" state (rather than partially initialized) when any value is missing or invalid.
- Treat `CODEWIKI_STRICT_MODE=true` as the expected setting for CI and any pipeline that feeds generated documentation into an automated publishing step, since it converts a hallucinated or incomplete dependency graph into a build failure instead of a silently degraded output.

For general environment and local-development setup not specific to security, see `../setup/environment.md` and `../setup/local-development.md`. For how generated documentation and architecture facts fit into the wider CodeWiki pipeline, see `../architecture/README.md` and `../../reference/architecture/README.md`.
