# Cli Models

The Cli Models module defines the data contracts used by the CodeWiki command-line workflow. It separates persistent configuration from an individual documentation-generation job, provides controlled conversion between JSON and typed Python objects, and records the lifecycle and results of generation runs.

The module is implemented in two files:

- `codewiki/cli/models/config.py` contains `AgentInstructions` and `Configuration`.
- `codewiki/cli/models/job.py` contains `DocumentationJob`, `GenerationOptions`, `JobStatistics`, `JobStatus`, and `LLMConfig`.

These models are intentionally lightweight dataclasses. They do not perform repository analysis or documentation generation themselves. Instead, they carry validated settings into the CLI core and preserve enough metadata to inspect, serialize, and report a generation job.

## Responsibilities

Cli Models has four primary responsibilities:

1. **Represent persistent settings** for the cluster, main, and fallback language models.
2. **Normalize user input** loaded from JSON, including numeric, boolean, status, and nested-object coercion.
3. **Bridge CLI settings to runtime configuration** through `Configuration.to_backend_config`.
4. **Track job lifecycle and output metadata** from pending state through completion or failure.

## Architecture Overview

The module has two cooperating model groups. Configuration models describe how a run should be performed, while job models describe a particular run and its outcome.

```mermaid
flowchart LR
    UserSettings["Persistent CLI Settings"] --> AgentInstructions["Agent Instructions"]
    UserSettings --> Configuration["Configuration"]
    Configuration --> Validation["URL And Model Validation"]
    Configuration --> BackendConfig["Backend Runtime Config"]
    AgentInstructions --> BackendConfig
    BackendConfig --> Generation["Documentation Generation"]
    Generation --> DocumentationJob["Documentation Job"]
    Generation --> JobStatistics["Job Statistics"]
    DocumentationJob --> Serialization["JSON Serialization"]
    Generation --> JobStatus["Job Status"]
```

`Configuration` is the main boundary between the CLI and the backend. It combines model selection, provider-specific API settings, token limits, temperature controls, decomposition limits, and agent instructions. `DocumentationJob` is the operational record for one invocation and can be serialized independently of the generation implementation.

## Configuration Models

### Agent Instructions

`AgentInstructions` stores optional customization for the documentation agent. Its fields support five kinds of customization:

- `include_patterns` limits attention to matching files.
- `exclude_patterns` removes matching files or directories.
- `focus_modules` identifies modules that deserve more detailed treatment.
- `doc_type` selects a documentation emphasis such as API, architecture, user guide, or developer documentation.
- `custom_instructions` carries free-form guidance.

The model provides a compact persistence and prompt interface:

- `to_dict()` omits empty values, keeping configuration files concise.
- `from_dict()` reconstructs the model from a mapping and tolerates missing keys.
- `is_empty()` allows callers to distinguish meaningful instructions from defaults.
- `get_prompt_addition()` converts documentation type, focus modules, and custom instructions into prompt text.

Known documentation types receive predefined guidance. Unknown values are preserved as a generic instruction, so adding a new type does not require changing the model first.

### Configuration

`Configuration` contains the persistent and runtime-relevant settings for documentation generation.

#### Model Providers

Three model roles are represented independently:

- `main_model` performs primary documentation generation.
- `cluster_model` supports module clustering and decomposition.
- `fallback_model` provides a fallback generation path.

Each role has optional API endpoint and version fields. API keys are runtime-only fields and are deliberately excluded from `to_dict()`. When keys are not supplied during backend conversion, `Configuration.to_backend_config()` obtains them through `ConfigManager` and the system keyring integration.

#### Generation Controls

The model exposes separate controls for each provider:

- Maximum token limits: `cluster_max_tokens`, `main_max_tokens`, and `fallback_max_tokens`.
- Sampling temperatures: `cluster_temperature`, `main_temperature`, and `fallback_temperature`.
- Capability flags indicating whether each provider supports temperature parameters.
- Provider-specific parameter names through the `*_max_token_field` fields.

It also defines decomposition limits:

- `max_token_per_module` limits clustered module size.
- `max_token_per_leaf_module` limits leaf-module size.
- `max_depth` limits hierarchical decomposition depth.

The defaults favor deterministic generation with zero temperature and provide larger budgets for cluster and main generation than for fallback generation.

#### Validation and Type Coercion

`Configuration.validate()` validates configured base URLs and all three model names through the CLI validation helpers. It only validates optional URLs when they are present.

`Configuration.from_dict()` is the JSON-loading boundary. It converts string representations into typed values and rejects malformed values with descriptive `ValueError` exceptions:

- Integer fields must be positive.
- Temperature fields must be numbers in the inclusive range from `0.0` through `2.0`.
- Boolean fields accept native booleans and the strings `true`, `1`, `yes`, `false`, `0`, and `no`.
- Nested `agent_instructions` data is converted with `AgentInstructions.from_dict()`.

Missing fields receive the dataclass defaults. Model names default to empty strings, allowing callers to use `is_complete()` before attempting a run.

#### Persistence

`Configuration.to_dict()` emits the durable settings needed to reconstruct a configuration. It includes model names, output and generation controls, optional provider URLs and API versions, and non-empty agent instructions. It does not emit runtime API keys.

`Configuration.is_complete()` checks that all three model names are present. This is a completeness check, not a full validation pass; callers should still invoke `validate()` to validate URLs and model-name syntax.

#### Backend Conversion

`Configuration.to_backend_config(repo_path, output_dir, ...)` creates the backend `Config` object used by the documentation-generation layer. The conversion performs three important operations:

1. It resolves missing provider keys through `ConfigManager`.
2. It merges runtime agent instructions over persisted instructions, using runtime values when provided and persisted values as fallbacks for fields omitted at runtime.
3. It forwards provider settings, token limits, temperatures, decomposition controls, repository path, and output directory to `Config.from_cli()`.

This method is the principal integration point between the CLI model layer and the backend configuration model. The backend dependency is imported inside the method, which keeps the model definition lightweight until conversion is requested.

## Job Models

### JobStatus

`JobStatus` is a string-backed enumeration with four states:

- `PENDING`: the job exists but has not started.
- `RUNNING`: generation is in progress.
- `COMPLETED`: generation finished successfully.
- `FAILED`: generation stopped with an error.

Because the enum inherits from `str`, serialized values are straightforward lowercase strings such as `pending` and `completed`.

### GenerationOptions

`GenerationOptions` records run-specific output behavior:

- `create_branch` requests branch creation for generated documentation.
- `github_pages` indicates GitHub Pages-oriented output or publication behavior.
- `no_cache` disables cached generation data.
- `custom_output` overrides the normal output location.

All options default to a conservative local-generation mode: no branch, no GitHub Pages mode, cache enabled, and no custom output path.

### JobStatistics

`JobStatistics` captures aggregate generation measurements:

- `total_files_analyzed` records the number of analyzed files.
- `leaf_nodes` records the number of leaf modules in the decomposition.
- `max_depth` records the deepest generated module level.
- `total_tokens_used` records aggregate language-model token use.

The zero-valued defaults make the object safe to create before analysis begins and allow partial results to be serialized after an interrupted run.

### LLMConfig

`LLMConfig` records the model context associated with a job: the main model, cluster model, and shared base URL. It is optional on `DocumentationJob`, allowing jobs to be loaded even when older records did not store model metadata.

This is a compact job snapshot, not a replacement for `Configuration`. It intentionally contains fewer fields and does not include API keys or fallback-provider details.

### DocumentationJob

`DocumentationJob` is the aggregate record for one documentation-generation invocation. It contains repository identity, output information, source revision, lifecycle timestamps, status, generated files, module count, options, model context, and statistics.

Important defaults are generated at construction time:

- `job_id` receives a UUID string.
- `timestamp_start` receives the current ISO-8601 timestamp.
- Lists and nested model objects receive independent default instances through factories.
- The initial status is `PENDING`.

The lifecycle methods provide a small state-transition API:

- `start()` sets `RUNNING` and refreshes `timestamp_start`.
- `complete()` sets `COMPLETED` and records `timestamp_end`.
- `fail(error_message)` sets `FAILED`, stores the error, and records `timestamp_end`.

The methods do not enforce transition legality. Callers are responsible for invoking them in the correct order and for deciding whether retries create a new job or reuse an existing record.

## Serialization Flow

Both model groups use explicit serialization rather than relying on `dataclasses.asdict()` for their public formats. This makes enum values, nested objects, optional fields, and secret handling deliberate.

```mermaid
flowchart TD
    JsonInput["JSON Mapping"] --> ConfigFromDict["Configuration.from_dict"]
    ConfigFromDict --> TypedConfig["Typed Configuration"]
    TypedConfig --> ConfigValidate["Configuration.validate"]
    TypedConfig --> ConfigToDict["Configuration.to_dict"]
    ConfigToDict --> JsonOutput["Persisted Configuration"]
    JobInput["Job Mapping"] --> JobFromDict["DocumentationJob.from_dict"]
    JobFromDict --> TypedJob["Typed Documentation Job"]
    TypedJob --> JobToDict["DocumentationJob.to_dict"]
    JobToDict --> JobJson["DocumentationJob.to_json"]
```

`DocumentationJob.from_dict()` is deliberately tolerant when reading stored data. It uses helper coercers for status, integers, generation options, language-model configuration, and statistics. Unknown status values fall back to `PENDING`; malformed integer values fall back to zero. This favors recoverability when loading historical or partially written job records.

`DocumentationJob.to_dict()` converts nested dataclasses to plain mappings and serializes `JobStatus` to its string value. `to_json()` then produces indented JSON suitable for logs, job files, or API responses.

## Runtime Interaction

The expected high-level flow is:

```mermaid
sequenceDiagram
    participant CLI as "CLI Command"
    participant Models as "Cli Models"
    participant Keys as "Config Manager And Keyring"
    participant Backend as "Backend Config"
    participant Generator as "Documentation Generator"
    participant Record as "Documentation Job"

    CLI->>Models: Load Configuration from JSON
    Models->>Models: Coerce and validate settings
    CLI->>Models: Convert settings for repository and output
    Models->>Keys: Resolve missing runtime API keys
    Keys-->>Models: Return provider credentials
    Models->>Backend: Build runtime Config
    CLI->>Record: Create pending job
    CLI->>Record: Mark job running
    CLI->>Generator: Start documentation generation
    Generator-->>Record: Update files, modules, and statistics
    Generator-->>CLI: Return success or error
    CLI->>Record: Mark completed or failed
    Record-->>CLI: Serialize job record
```

The model layer does not dictate how the CLI invokes the generator, updates statistics, or stores job records. It supplies stable objects and conversion methods so those concerns can evolve independently.

## Invariants And Edge Cases

- API keys are never included in `Configuration.to_dict()` or job serialization.
- `Configuration.is_complete()` only checks model-name presence; it does not replace `validate()`.
- Optional provider URLs and API versions are omitted from persisted configuration when they are `None`.
- Empty agent instructions are omitted from persisted configuration.
- Runtime instruction values take precedence field by field, while missing runtime values fall back to persistent values.
- `DocumentationJob` timestamps are strings in ISO-8601 format rather than `datetime` objects, making JSON serialization direct.
- Job status coercion is forgiving, whereas configuration numeric conversion is intentionally strict.
- Mutable defaults are created with factories, preventing jobs from sharing option, statistics, or file-list instances.
- The job model records errors but does not raise or classify them; the caller supplies the error message.

## Extension Guidance

When adding a configuration field, update all of the following consistently:

1. The dataclass field and default.
2. `Configuration.to_dict()`.
3. `Configuration.from_dict()` and any type coercion required.
4. `Configuration.to_backend_config()` and the backend conversion contract.
5. Validation or completeness checks when the field is required.

When adding job metadata, update the dataclass, `to_dict()`, and `from_dict()`. If the field is nested, add a dedicated coercion helper so old records remain loadable. For new lifecycle states, update `JobStatus`, status coercion, and any consumers that interpret terminal states.

## Source Map

The implementation is organized as follows:

- `codewiki/cli/models/config.py`: persistent configuration, agent instructions, validation, serialization, and backend conversion.
- `codewiki/cli/models/job.py`: job lifecycle, run options, statistics, model snapshot, coercion, and JSON serialization.

For behavior outside these data contracts, consult the CLI core, backend configuration, and documentation-generation components in the surrounding module tree.
