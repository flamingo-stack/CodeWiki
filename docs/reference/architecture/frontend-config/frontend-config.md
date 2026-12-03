# Frontend Config

The Frontend Config module centralizes runtime defaults and filesystem setup for the CodeWiki web application. It is implemented by `WebAppConfig`, a class-level configuration object that defines output locations, queue and retention policies, server defaults, and Git clone behavior.

The class also provides two operational helpers: one creates the required output directories, and the other converts a supplied path to an absolute path. Because the settings are class attributes, callers can read or override them without constructing a configuration instance.

## Purpose And Responsibilities

The Frontend Config module has four primary responsibilities:

- Define the directories used for generated output, cached content, and temporary files.
- Provide default limits and timing policies for frontend job processing and cleanup.
- Supply local server and Git repository processing defaults.
- Prepare the filesystem before components begin writing files.

The module contains no web routes, background worker loop, cache implementation, repository processing logic, or model definitions. Those concerns belong to the surrounding frontend modules. Frontend Config supplies the shared settings those components can consume.

## Architecture Overview

`WebAppConfig` is a dependency-light boundary between frontend services and the operating environment. It imports only Python's `os` module and `pathlib.Path`, so configuration setup does not require the web framework, a database, Git, or an external service.

```mermaid
flowchart LR
    FrontendModules["Frontend Modules"] --> WebAppConfig["WebAppConfig"]
    WebAppConfig --> PathLibrary["Python Path Library"]
    WebAppConfig --> OperatingSystem["Operating System"]
    WebAppConfig --> OutputFilesystem["Output Filesystem"]
    FrontendModules --> QueuePolicy["Queue And Retention Defaults"]
    FrontendModules --> ServerPolicy["Server And Git Defaults"]
```

The frontend modules listed in the module tree can use the configuration values according to their responsibilities:

- Background and cache processing can use the cache, temporary, output, expiry, cleanup, retry, and queue settings.
- GitHub processing can use the clone timeout and shallow-clone depth.
- Route or application startup code can use the default host and port and can call directory initialization.
- Frontend models represent job and repository state; they do not define the operational defaults in this module.

These relationships describe the intended configuration boundary. The supplied source file does not import those modules directly.

## Configuration Surface

All settings are class attributes on `WebAppConfig`.

### Directory Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `CACHE_DIR` | `./output/cache` | Directory for cached frontend data. |
| `TEMP_DIR` | `./output/temp` | Directory for temporary processing artifacts. |
| `OUTPUT_DIR` | `./output` | Root directory for application output. |

The paths are relative paths as written. Their effective location depends on the process working directory. `ensure_directories()` creates all three paths with parent-directory creation enabled.

### Queue And Retention Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `QUEUE_SIZE` | `100` | Default capacity for queued work. |
| `CACHE_EXPIRY_DAYS` | `365` | Cache retention period in days. |
| `JOB_CLEANUP_HOURS` | `24000` | Job cleanup interval or age threshold, expressed in hours by convention. |
| `RETRY_COOLDOWN_MINUTES` | `3` | Minimum retry cooldown, expressed in minutes. |

The class stores these values but does not enforce them. Queue management, cache expiration, cleanup, and retry scheduling must interpret and apply them in the consuming components.

### Server Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `DEFAULT_HOST` | `127.0.0.1` | Local loopback host used by default. |
| `DEFAULT_PORT` | `8000` | Default application port. |

These defaults are appropriate for local development. The source file does not provide environment-variable loading, command-line parsing, validation, or production deployment overrides.

### Git Settings

| Setting | Default | Meaning |
| --- | --- | --- |
| `CLONE_TIMEOUT` | `300` | Maximum clone operation duration, in seconds by convention. |
| `CLONE_DEPTH` | `1` | Shallow clone depth, limiting repository history fetched by default. |

The configuration module does not execute Git commands. Repository processing code is responsible for passing these values to its Git client or subprocess implementation.

## Directory Initialization

The `ensure_directories()` class method creates the cache, temporary, and output directories:

```mermaid
flowchart TD
    Start["Directory Initialization Requested"] --> Collect["Collect Cache, Temp, And Output Paths"]
    Collect --> Iterate["Process Each Directory"]
    Iterate --> Create["Create Directory With Parent Creation"]
    Create --> More{{"More Directories?"}}
    More -->|"Yes"| Iterate
    More -->|"No"| Ready["Filesystem Ready"]
```

The implementation builds a list containing `CACHE_DIR`, `TEMP_DIR`, and `OUTPUT_DIR`, then calls `Path(directory).mkdir(parents=True, exist_ok=True)` for each entry.

This behavior has two important properties:

1. Missing parent directories are created automatically.
2. Existing directories do not cause an error because `exist_ok=True` is used.

The method returns `None`. Errors from the underlying filesystem, such as permission failures or invalid paths, are not caught or translated by this module and therefore propagate to the caller.

## Absolute Path Resolution

The `get_absolute_path(path: str) -> str` class method delegates to `os.path.abspath(path)`.

```mermaid
sequenceDiagram
    participant Caller
    participant Config as WebAppConfig
    participant OS as Operating System
    Caller->>Config: get_absolute_path(relative path)
    Config->>OS: Resolve path against current working directory
    OS-->>Config: Absolute path string
    Config-->>Caller: Return absolute path
```

Resolution is based on the process's current working directory at call time. The method does not create the path, check whether it exists, normalize application-specific directories, or resolve symlinks.

## Component Interaction

The expected interaction pattern is configuration lookup followed by operation in a consuming frontend component.

```mermaid
flowchart TD
    Startup["Application Startup"] --> Initialize["WebAppConfig.ensure_directories()"]
    Initialize --> Routes["Frontend Route Layer"]
    Routes --> Submit["Accept Repository Or Job Request"]
    Submit --> Background["Background Processing"]
    Background --> Cache["Use CACHE_DIR And TEMP_DIR"]
    Background --> Git["Use CLONE_TIMEOUT And CLONE_DEPTH"]
    Background --> Queue["Use QUEUE_SIZE"]
    Cache --> Retention["Apply Cache And Job Retention Policies"]
    Git --> Output["Write Generated Data Under OUTPUT_DIR"]
    Queue --> Output
```

This flow separates policy from execution. Frontend Config defines values and filesystem preparation, while route handling, background work, caching, GitHub processing, and job models perform the actual work.

## Runtime Behavior

### Class-Level Access

Because all settings and helpers are class-level, callers can use the class directly:

```python
from CodeWiki.codewiki.src.fe.config import WebAppConfig

WebAppConfig.ensure_directories()
cache_path = WebAppConfig.get_absolute_path(WebAppConfig.CACHE_DIR)
port = WebAppConfig.DEFAULT_PORT
```

The example demonstrates the supported access style without requiring an instance. The source does not define an initializer or instance state.

### Mutability And Overrides

Class attributes can be reassigned at runtime by application code or tests. For example, a test may replace `OUTPUT_DIR` with a temporary location before calling `ensure_directories()`. Since the module does not define a validation layer, callers should ensure that overridden values have the expected type and path semantics.

A reassignment affects subsequent class-level reads and directory initialization calls. Existing directories are not renamed or removed automatically when a setting changes.

## Startup And Processing Sequence

A typical application lifecycle using this module is:

1. Load the class defaults or apply application-level overrides.
2. Call `ensure_directories()` before any component writes cache, temporary, or generated output.
3. Resolve relative paths with `get_absolute_path()` when an absolute filesystem location is required.
4. Start the web application using `DEFAULT_HOST` and `DEFAULT_PORT`, unless another layer supplies overrides.
5. Process repository jobs using queue, retry, cleanup, cache, and Git settings.
6. Leave cleanup and retention enforcement to the consuming services.

```mermaid
stateDiagram-v2
    [*] --> DefaultsLoaded
    DefaultsLoaded --> DirectoriesEnsured
    DirectoriesEnsured --> ApplicationReady
    ApplicationReady --> JobProcessing
    JobProcessing --> ApplicationReady
    ApplicationReady --> Shutdown
    Shutdown --> [*]
```

The state diagram represents the configuration-related lifecycle only. It does not imply that `WebAppConfig` owns application startup, job scheduling, or shutdown.

## Error Handling And Operational Considerations

- Filesystem exceptions from `mkdir()` propagate to the caller. Startup code should report them clearly and stop or choose an explicit recovery strategy.
- Relative directory settings depend on the current working directory. Service managers and deployment scripts should set that directory deliberately or resolve paths before use.
- `get_absolute_path()` returns a string even when the target does not exist. Existence checks belong to the caller.
- The class does not validate port ranges, timeout values, queue capacity, or retention periods.
- `JOB_CLEANUP_HOURS` is numerically large compared with the other cleanup-related settings. Consumers should confirm whether it represents an age threshold or a scheduling interval before changing behavior.
- `CLONE_DEPTH = 1` reduces download size but does not provide full repository history. Consumers that need history, tags, or older revisions may need an explicit override.
- Directory creation is idempotent for existing directories, but concurrent callers still depend on normal filesystem permissions and platform behavior.

## Testing Guidance

Tests for Frontend Config should focus on observable filesystem and path behavior:

- Override the directory class attributes with isolated temporary paths.
- Call `ensure_directories()` and verify that cache, temporary, and output directories exist.
- Call `ensure_directories()` a second time to verify idempotent behavior.
- Verify that `get_absolute_path()` resolves relative input against the active working directory.
- Verify that absolute input remains absolute.
- Exercise permission or invalid-path failures at the boundary where the application expects to handle them.
- Restore class attributes after each test because overrides persist on the class.

The supplied source does not include validation, environment loading, or test-specific configuration behavior.

## Extension Guidelines

When extending Frontend Config, preserve its role as a small, framework-independent configuration boundary:

- Add new settings as clearly named class attributes with documented units.
- Keep path settings grouped with the directory settings.
- Prefer explicit units in names such as seconds, minutes, hours, or days when adding timing values.
- Keep filesystem setup in `ensure_directories()` if a new required output directory is introduced.
- Avoid silently changing existing defaults because queue capacity, retention, server binding, and Git behavior are externally observable.
- Add validation or environment-based loading as a separate, deliberate concern rather than assuming the current class already provides it.

## Source Component

The module's core component is `WebAppConfig`, defined in `codewiki/src/fe/config.py`. It consists of configuration constants and the following class methods:

| Component | Responsibility |
| --- | --- |
| `WebAppConfig.ensure_directories()` | Create configured cache, temporary, and output directories. |
| `WebAppConfig.get_absolute_path(path)` | Convert a path to an absolute path using the process working directory. |
