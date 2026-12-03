# Core Config

The Core Config module provides the central runtime configuration model for CodeWiki. It gathers repository and output paths, documentation-depth limits, model-provider settings, token and temperature controls, agent customization, and optional Mermaid output locations into one validated `Config` object.

The module is used at the boundary between configuration sources and the documentation pipeline. It converts command-line arguments, web-job inputs, environment variables, or persisted CLI settings into a consistent configuration that downstream orchestration, dependency analysis, documentation generation, and frontend workers can consume.

Source: [Core Config implementation](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/config.py)

## Responsibilities

Core Config has five primary responsibilities:

1. Define defaults for output locations, module-tree filenames, depth, and token budgets.
2. Represent all runtime settings needed by the documentation-generation pipeline.
3. Construct configuration from CLI, web, environment, and `ConfigManager` sources.
4. Validate repository paths, credentials, provider endpoints, numeric limits, temperatures, and token-field names.
5. Expose agent instructions in a form that prompt-building stages can apply safely.

It is configuration infrastructure rather than a job runner. It does not clone repositories, analyze source code, call an LLM, or write documentation itself. Those operations are performed by surrounding modules such as the CLI core, agent orchestration, dependency-analysis core, documentation generation, and frontend background processing modules.

## Position in the System

The module sits between configuration producers and execution components. CLI and web entry points provide repository and output information, while environment variables or the CLI `ConfigManager` provide provider settings. The resulting object is then passed into the components that perform repository analysis and documentation generation.

```mermaid
flowchart LR
    CliArgs["CLI Arguments"] --> ConfigFactory["Config Factory Methods"]
    WebJob["Web Job Inputs"] --> ConfigFactory
    Environment["Environment Variables"] --> ConfigFactory
    ConfigManager["ConfigManager Settings"] --> ConfigFactory
    ConfigFactory --> ConfigObject["Validated Config"]
    ConfigObject --> AgentOrchestration["Agent Orchestration"]
    ConfigObject --> DependencyAnalysis["Dependency Analysis"]
    ConfigObject --> DocumentationGeneration["Documentation Generation"]
    ConfigObject --> FrontendWorker["Frontend Background Worker"]
```

The direct source-level integration with `ConfigManager` is intentionally deferred inside `from_config_manager`. This keeps the module importable without eagerly importing the CLI configuration implementation and avoids making every configuration path depend on CLI-only code.

## Configuration Model

`Config` is a dataclass with required core fields and optional provider-specific fields.

### Repository And Output Fields

| Field | Purpose |
| --- | --- |
| `repo_path` | Repository directory that will be analyzed and documented. |
| `output_dir` | Base or temporary output directory used by the active construction path. |
| `dependency_graph_dir` | Location for dependency graph artifacts. |
| `docs_dir` | Destination for generated documentation. |
| `max_depth` | Maximum depth for hierarchical module decomposition. |
| `diagrams_dir` | Optional separate directory for extracted Mermaid diagrams. |

The output layout constants are:

- `output` as the base output directory.
- `dependency_graphs` for dependency graph artifacts.
- `docs` for generated documentation.
- `first_module_tree.json` and `module_tree.json` for module-tree data.
- `README.md` for the generated overview.

`from_args` creates a repository-specific documentation directory beneath `output/docs`, sanitizing the repository directory name by replacing non-alphanumeric characters with underscores. `from_cli` instead uses the supplied output directory for documentation and creates a `temp` subdirectory for intermediate output.

### Provider Fields

The configuration supports three provider roles:

- **Cluster provider**: used for clustering or upstream module organization.
- **Main provider**: used for primary documentation generation.
- **Fallback provider**: used when the primary generation path needs a fallback model.

Each role has a model, API key, base URL, optional API version, maximum-token setting, temperature, temperature-support flag, and maximum-token parameter name. The supported parameter names are `max_tokens` and `max_completion_tokens`, allowing providers with different request schemas to be configured without changing downstream code.

API keys are required at construction time. They are runtime-only fields and are excluded from ordinary serialization.

### Token And Depth Defaults

The module defines these defaults:

| Setting | Default |
| --- | ---: |
| `DEFAULT_MAX_TOKENS` | `32768` |
| `DEFAULT_MAX_TOKEN_PER_MODULE` | `36369` |
| `DEFAULT_MAX_TOKEN_PER_LEAF_MODULE` | `16000` |
| `MAX_DEPTH` | `2` |

The legacy names `MAX_TOKEN_PER_MODULE` and `MAX_TOKEN_PER_LEAF_MODULE` remain aliases for backward compatibility.

### Agent Instructions

The optional `agent_instructions` mapping can provide:

- `include_patterns` for files that should be included.
- `exclude_patterns` for files that should be excluded.
- `focus_modules` for modules requiring additional documentation detail.
- `doc_type` for selecting an API, architecture, user-guide, developer, or custom documentation emphasis.
- `custom_instructions` for additional prompt guidance.

The convenience properties return these values without requiring callers to know the mapping structure. `custom_instructions` also supports instruction objects exposing `to_dict()`, which allows the configuration to accept both plain dictionaries and compatible model objects.

## Construction Paths

The class provides four construction paths, each suited to a different execution context.

### `from_args`

`from_args` accepts an `argparse.Namespace` containing `repo_path`. It reads the fallback model and all three API keys from environment variables, applies module defaults, and uses `LLM_BASE_URL` for all provider base URLs.

Required environment variables are:

- `FALLBACK_MODEL`
- `CLUSTER_API_KEY`
- `MAIN_API_KEY`
- `FALLBACK_API_KEY`

The module-level defaults for `MAIN_MODEL`, `CLUSTER_MODEL`, and `LLM_BASE_URL` are read after loading the dotenv file. `CLUSTER_MODEL` defaults to `MAIN_MODEL`, while the default base URL is `http://0.0.0.0:4000/` when no environment override is present.

### `from_web_job`

`from_web_job` adapts the web application’s inputs to the same environment-driven behavior as `from_args`. It creates a small namespace containing the supplied repository path, delegates construction to `from_args`, and then replaces `docs_dir` with the job-specific directory supplied by the web worker.

This keeps CLI and web configuration behavior aligned while avoiding a fake argument-building implementation in the frontend background worker.

### `from_cli`

`from_cli` is the explicit, fully parameterized constructor. It is appropriate when a caller already has provider configuration, token budgets, temperatures, API versions, and agent instructions available as values.

Its validation sequence is:

1. Require non-empty cluster, main, and fallback API keys.
2. Require non-empty base URLs for all three providers.
3. Coerce token and depth values to integers when possible.
4. Coerce temperatures to floating-point values when possible.
5. Require positive token budgets and positive depth.
6. Require temperatures in the inclusive range `0.0` through `2.0`.
7. Require each token-field name to be `max_tokens` or `max_completion_tokens`.
8. Construct the object and validate that `repo_path` exists and is a directory.

After validation, the constructor sets `output_dir` to `output_dir/temp`, `dependency_graph_dir` below that temporary directory, and `docs_dir` to the caller’s supplied output directory.

### `from_config_manager`

`from_config_manager` bridges persisted CLI configuration into the explicit constructor. It verifies that the manager has loaded a configuration, retrieves all three API keys, checks that the three model names exist, converts persisted agent instructions to a dictionary when available, and delegates the remaining validation to `from_cli`.

The method raises an actionable error when a required key, model, or loaded configuration is missing. The CLI configuration manager is therefore the source of persisted settings, while `Config` remains the normalized runtime representation.

## Construction Flow

```mermaid
flowchart TD
    Start["Configuration Request"] --> Context{{"Execution Context?"}}
    Context -->|"CLI arguments"| Args["from_args"]
    Context -->|"Web job"| Web["from_web_job"]
    Context -->|"Explicit values"| Cli["from_cli"]
    Context -->|"Persisted CLI settings"| Manager["from_config_manager"]
    Manager --> Cli
    Args --> EnvCheck["Resolve Environment Values"]
    Web --> EnvCheck
    EnvCheck --> Object["Build Config"]
    Cli --> Validate["Validate Required Values"]
    Validate --> PathCheck["Validate Repository Path"]
    PathCheck --> Object
    Object --> Ready["Configuration Ready"]
```

## Validation Behavior

### Credentials And Endpoints

All provider roles are mandatory. Missing credentials fail immediately rather than allowing a partially configured pipeline to reach a model call. `from_args` checks environment variables, while `from_cli` checks explicit arguments and rejects empty strings after trimming.

All provider base URLs are also mandatory for `from_cli`. Although the dataclass fields are typed as optional to represent provider configurations that may omit optional metadata, the explicit constructor requires actual endpoint values for every active provider.

### Numeric Values

The explicit constructor accepts numeric strings and converts them when possible. Invalid values produce `ValueError` messages naming the affected field and received value. Positive-value checks apply to:

- Per-provider maximum tokens.
- Per-module and per-leaf-module token budgets.
- Maximum decomposition depth.

Temperatures have a separate range check and must remain between `0.0` and `2.0`.

### Repository Path

`validate_repo_path` checks both existence and directory status. A path that does not exist and a path that points to a non-directory produce different errors, making deployment and job-input failures easier to diagnose.

## Serialization And Secret Handling

`to_dict` uses dataclass serialization and, by default, removes `cluster_api_key`, `main_api_key`, and `fallback_api_key`. This prevents accidental persistence, caching, or logging of provider secrets.

Callers can pass `include_secrets=True` only when they explicitly need a complete in-process transfer within the same trust boundary. `from_dict` filters unknown keys against the dataclass fields before constructing a `Config`, but it cannot reconstruct a fully functional instance when required secret fields were omitted. In that case, Python raises a missing-required-field error unless the caller supplies the secrets separately.

```mermaid
flowchart LR
    ConfigObject["Config Object"] --> Serialize["to_dict"]
    Serialize --> SecretPolicy{{"include_secrets?"}}
    SecretPolicy -->|"No"| SafeData["Non-secret Configuration"]
    SecretPolicy -->|"Yes"| FullData["Complete Runtime Configuration"]
    SafeData --> Storage["Persistence, Cache, or Log"]
    FullData --> TrustedTransfer["Explicit Trusted Transfer"]
    InputData["Configuration Dictionary"] --> Deserialize["from_dict"]
    Deserialize --> Filter["Keep Known Dataclass Fields"]
    Filter --> Rebuilt["Config Instance"]
```

The serialization boundary should be treated as a security boundary. A non-secret dictionary is suitable for ordinary persistence, but it is not sufficient by itself to start a new model-enabled job.

## Prompt Customization

`get_prompt_addition` translates agent instructions into newline-separated prompt additions.

The method behaves as follows:

1. Return an empty string when no agent instructions are configured.
2. Translate known documentation types into specific guidance for API, architecture, user-guide, and developer documentation.
3. Preserve unknown documentation types as a custom focus instruction.
4. Add a detailed-focus instruction for each configured focus module.
5. Add custom instructions after escaping curly braces with `escape_format_braces`.
6. Join all additions with newline separators.

Escaping braces is important because downstream prompt templates may use `.format()`. JSON-like custom instructions, including external repository configuration, could otherwise be interpreted as format placeholders and raise a `KeyError`.

```mermaid
flowchart TD
    Instructions["Agent Instructions"] --> Present{{"Configured?"}}
    Present -->|"No"| Empty["Return Empty Prompt Addition"]
    Present -->|"Yes"| DocType["Translate Documentation Type"]
    DocType --> Focus["Add Focus Modules"]
    Focus --> Custom{{"Custom Instructions?"}}
    Custom -->|"No"| Join["Join Additions"]
    Custom -->|"Yes"| Escape["Escape Format Braces"]
    Escape --> Join
    Join --> Prompt["Prompt Addition Text"]
```

## Runtime Context Flag

The module maintains a process-level `_CLI_CONTEXT` flag with `set_cli_context` and `is_cli_context` helpers. The flag distinguishes CLI execution from web-app execution for consumers that need context-sensitive behavior.

The flag is separate from the `Config` dataclass. It is not part of serialized configuration and does not alter the validation performed by the constructors. Callers should set it deliberately at the CLI entry point and avoid treating it as a substitute for provider or job configuration.

## Integration With Neighboring Modules

Core Config supplies configuration to the broader module tree:

- The CLI core uses `ConfigManager` and related generators to obtain or consume normalized settings.
- Agent orchestration and agent tools use repository, output, model, and instruction settings while coordinating generation.
- Dependency-analysis core and its language analyzers use repository and graph output locations, depth limits, and token budgets during analysis and clustering.
- Documentation generation uses documentation destinations, model settings, and prompt additions.
- Frontend configuration and background processing use `from_web_job` to create job-specific documentation output.
- Shared file utilities operate on the paths selected by the configuration.
- LLM services consume the provider model, endpoint, token, temperature, API-version, and token-field settings.

These relationships describe runtime responsibilities without duplicating the implementation details of those modules. Their own module documentation should be consulted for execution-specific behavior.

## Operational Considerations

### Environment Loading

`load_dotenv()` runs when the module is imported, so local dotenv values can supply model and endpoint defaults before construction. Deployment environments should still provide all required provider credentials explicitly.

### Provider Compatibility

Provider-specific token-field names and temperature-support flags allow downstream request builders to adapt to different APIs. The flags are stored by Core Config; this module does not itself decide how an LLM client uses them.

### Output Directory Semantics

Callers should distinguish the intermediate output path from the final documentation path:

- `from_args` places documentation below a repository-specific directory under `output/docs`.
- `from_cli` places intermediate artifacts below `output_dir/temp` and final documentation directly under `output_dir`.
- `from_web_job` overrides the documentation directory with the web job’s requested location.

### Failure Handling

Configuration errors are raised as `ValueError` with field-specific messages. Entry points should surface these messages to operators and stop the job before repository analysis or model calls begin.

## Summary

Core Config is the normalized configuration contract for CodeWiki. It unifies CLI, web, environment, and persisted settings; validates the values required by the generation pipeline; keeps provider secrets out of ordinary serialized output; and converts agent customization into safe prompt additions. Its most important invariant is that a returned `Config` has a valid repository path and complete provider configuration for the construction path that created it.
