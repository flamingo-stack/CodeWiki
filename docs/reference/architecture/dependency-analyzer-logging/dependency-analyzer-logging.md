# Dependency Analyzer Logging

The Dependency Analyzer Logging module provides terminal-oriented logging configuration for CodeWiki. Its central component, `ColoredFormatter`, converts standard Python log records into compact, color-coded lines that make dependency-analysis activity easier to scan during interactive runs and troubleshooting.

The module also exposes application-wide and module-scoped setup functions. These functions install a `StreamHandler` on standard output, apply the formatter, and control logger levels and propagation behavior.

## Purpose And Scope

Dependency Analyzer Logging is a presentation and configuration layer around Python's standard `logging` package. It does not analyze source code, build dependency graphs, or persist log records. Those responsibilities belong to the dependency-analysis core, analyzer implementations, and graph/model utilities.

Its responsibilities are to:

- Initialize Colorama for cross-platform terminal color support.
- Map log severity levels to readable colors.
- Format timestamps, severity names, messages, and exception traces.
- Configure the root logger for application-wide output.
- Configure an individual named logger without duplicate propagation.
- Replace existing handlers when configuration is explicitly applied.

## Architecture Overview

```mermaid
flowchart TD
    Application["CodeWiki Application"] --> Setup["Logging Setup Functions"]
    Setup --> Root["Root Logger"]
    Setup --> Module["Named Module Logger"]
    Root --> Console["Console Handler"]
    Module --> ConsoleModule["Module Console Handler"]
    Console --> Formatter["ColoredFormatter"]
    ConsoleModule --> Formatter
    Formatter --> Colorama["Colorama Terminal Support"]
    Formatter --> Stdout["Standard Output"]
```

`ColoredFormatter` is shared by both configuration paths. The root-logger path is intended for application-wide configuration, while the module-logger path isolates output for one named logger and disables propagation to prevent the same record from being emitted twice.

## Core Component

### ColoredFormatter

`ColoredFormatter` subclasses `logging.Formatter` and overrides `format(record)`.

The formatter produces a line with three logical parts:

```text
[HH:MM:SS] LEVEL    message
```

The rendered parts use these colors:

| Part | Color Source | Behavior |
| --- | --- | --- |
| Timestamp | `Fore.BLUE` | Displays the formatted time in `HH:MM:SS` form. |
| `DEBUG` | `Fore.BLUE` | Uses the debug color. |
| `INFO` | `Fore.CYAN` | Uses the normal-operation color. |
| `WARNING` | `Fore.YELLOW` | Highlights conditions requiring attention. |
| `ERROR` | `Fore.RED` | Highlights errors. |
| `CRITICAL` | `Fore.RED` plus `Style.BRIGHT` | Emphasizes critical failures. |
| Message | Severity color | Uses the same color as the level. |

The implementation pads the level name to eight characters. This keeps messages aligned across different severity levels. The module name is not included as a separate column, despite the component-level color definitions containing a module entry.

When a record contains exception information, `format` appends the result of `formatException` on a new line. This preserves the standard logging traceback formatting while retaining the colored primary log line.

## Logging Configuration Paths

### Application-Wide Configuration

`setup_logging(level=logging.INFO)` configures the root logger:

1. Creates a `logging.StreamHandler` targeting `sys.stdout`.
2. Applies the requested level to the handler.
3. Instantiates `ColoredFormatter` and assigns it to the handler.
4. Sets the root logger to the requested level.
5. Clears existing root handlers.
6. Adds the new console handler.

Clearing existing handlers is intentional for this configuration path: it prevents repeated setup from producing duplicate application-wide output. It also means callers should invoke this function at a deliberate application boundary, such as startup.

### Module-Scoped Configuration

`setup_module_logging(module_name, level=logging.INFO)` configures a named logger and returns it:

1. Retrieves the logger using `logging.getLogger(module_name)`.
2. Sets the logger level.
3. Creates a standard-output stream handler.
4. Applies the requested level to the handler.
5. Attaches a `ColoredFormatter`.
6. Clears handlers already attached to that named logger.
7. Adds the new handler.
8. Sets `propagate` to `False`.

Disabling propagation prevents records from traveling to the root logger and being printed a second time. The returned logger can then be used directly by a focused subsystem.

## Record Formatting Flow

```mermaid
flowchart LR
    Record["Log Record"] --> Level["Read Severity"]
    Level --> LevelColor["Select Level Color"]
    Record --> Time["Format Timestamp"]
    Record --> Message["Read Message"]
    Record --> Exception["Check Exception Info"]
    LevelColor --> Compose["Compose Colored Log Line"]
    Time --> Compose
    Message --> Compose
    Compose --> HasException{{"Exception Present?"}}
    HasException -->|"Yes"| Traceback["Append Formatted Exception"]
    HasException -->|"No"| Output["Return Formatted Text"]
    Traceback --> Output
```

The formatter reads the already-created `LogRecord`; it does not create records, filter them, or decide whether a message should be emitted. Level filtering occurs on the logger and handler before formatting is used for output.

## Configuration Interaction

```mermaid
sequenceDiagram
    participant Caller as Application Startup
    participant Setup as Logging Setup
    participant Logger as Logger Registry
    participant Handler as Stream Handler
    participant Formatter as Colored Formatter
    participant Output as Standard Output
    Caller->>Setup: Choose setup path and level
    Setup->>Logger: Get root or named logger
    Setup->>Logger: Clear configured handlers
    Setup->>Handler: Create handler for stdout
    Setup->>Formatter: Create formatter
    Setup->>Handler: Attach formatter
    Setup->>Logger: Attach handler and set level
    Setup->>Logger: Disable propagation for named logger
    Logger-->>Caller: Return configured logger when module-scoped
    Caller->>Logger: Emit log record
    Logger->>Handler: Pass record when enabled
    Handler->>Formatter: Format record
    Formatter->>Output: Write colored text
```

## Dependency Relationships

The module uses the following runtime building blocks:

- Python `logging` for loggers, handlers, records, severity levels, and base formatting behavior.
- Python `sys` for the standard-output stream.
- `colorama.Fore` for foreground colors.
- `colorama.Style` for reset and bright styling.
- `colorama.init` for cross-platform terminal initialization.

The module is consumed conceptually by the dependency-analysis services and language-specific analyzers when they emit diagnostic messages. The supplied component source does not establish a direct caller relationship, so those integrations should be treated as logging infrastructure available to the rest of CodeWiki rather than as documented imports from a particular analyzer.

## Relationship To The Dependency Analyzer

Dependency Analyzer Logging sits beside, rather than inside, the analysis pipeline:

```mermaid
flowchart TD
    Source["Repository Source Files"] --> Analyzer["Language Analyzer"]
    Analyzer --> Analysis["Analysis Service"]
    Analysis --> Graph["Dependency Graph Builder"]
    Analyzer -.-> Log["Dependency Analyzer Logging"]
    Analysis -.-> Log
    Graph -.-> Log
    Log --> Terminal["Readable Terminal Diagnostics"]
```

The language-specific analyzers identify syntax and relationships. The analysis service coordinates analysis, and graph utilities represent results. Dependency Analyzer Logging gives those stages a common terminal format for progress messages, warnings, errors, and exceptions without changing analysis results.

## Severity And Output Behavior

The `COLORS` mapping contains explicit entries for `DEBUG`, `INFO`, `WARNING`, `ERROR`, and `CRITICAL`. If a record uses an unlisted level name, the formatter falls back to an empty level color. The output still contains the level name and message, and reset codes remain present.

Color reset codes are added after colored timestamps, levels, and messages. This prevents terminal styling from leaking into subsequent shell output when the terminal supports ANSI styling. Colorama initialization is performed when the module is imported, before setup functions are called.

Handlers write to `sys.stdout`, not `sys.stderr`. Consumers that separate normal output and diagnostics should account for this behavior when launching CodeWiki or capturing logs.

## Operational Considerations

### Repeated Setup

Both setup functions clear handlers on the logger they configure. Repeated calls therefore replace the module's prior console handler rather than accumulating handlers. This is useful for reconfiguration, but it can remove handlers installed by another part of the application on the same logger.

### Root And Named Logger Interaction

`setup_logging` configures the root logger but does not explicitly disable propagation for named loggers. `setup_module_logging` does disable propagation for its selected logger. Applications should choose one ownership strategy for a logger to avoid unexpected duplication or bypassing centralized handlers.

### Logging Levels

The requested `level` is applied to both the logger and its handler. A record must pass both thresholds before it is formatted and emitted. Setting a named logger to `DEBUG` is appropriate for focused diagnostics, while the default `INFO` level keeps normal runs less verbose.

### Exception Reporting

Exception information is appended only when the record includes `exc_info`. Callers should use standard exception-aware logging patterns so that tracebacks are available to the formatter.

## Example Usage

The module's public setup functions can be used with the standard logging API:

```python
import logging

from codewiki.src.be.dependency_analyzer.utils.logging_config import setup_logging

setup_logging(level=logging.INFO)
logger = logging.getLogger("dependency_analyzer")
logger.info("Dependency analysis started")
logger.warning("A source file could not be resolved")
```

For a subsystem-specific logger, use the module-scoped setup function:

```python
import logging

from codewiki.src.be.dependency_analyzer.utils.logging_config import setup_module_logging

logger = setup_module_logging("dependency_analyzer.python", level=logging.DEBUG)
logger.debug("Inspecting imports")

try:
    raise ValueError("Example failure")
except ValueError:
    logger.exception("Dependency analysis failed")
```

The examples demonstrate the configuration contract shown by the source: setup is explicit, loggers remain standard Python loggers, and formatting is applied at the handler boundary.

## Testing And Maintenance Guidance

Tests for Dependency Analyzer Logging should verify behavior rather than terminal appearance alone:

- A formatter includes the `HH:MM:SS` timestamp structure.
- Severity names are padded consistently.
- Known levels select their configured color values.
- Messages are reset after colored output.
- Exception information is appended when `exc_info` is present.
- Application-wide setup replaces root handlers and installs a standard-output handler.
- Module-scoped setup returns the requested logger and disables propagation.
- Repeated setup does not create duplicate handlers on the configured logger.
- Log-level filtering prevents records below the configured threshold from reaching the handler.

Terminal color behavior can vary by platform and capture mechanism. Tests should therefore be able to inspect formatter output with ANSI sequences enabled or normalized, rather than relying only on visual inspection.

## Limitations And Extension Points

Dependency Analyzer Logging intentionally remains small and terminal-focused. The current implementation does not provide:

- File or structured logging handlers.
- JSON output.
- Correlation IDs or repository/job context.
- Log rotation.
- Configurable timestamp formats.
- A separate module-name column in rendered output.
- A custom filter for suppressing or enriching records.

Potential extensions should preserve the current separation between record formatting and logger configuration. New output destinations can reuse `ColoredFormatter` where terminal styling is appropriate, while machine-readable destinations should generally use a separate formatter without ANSI escape sequences.

## Summary

Dependency Analyzer Logging standardizes human-readable diagnostics for CodeWiki's dependency-analysis runtime. `ColoredFormatter` provides severity-aware terminal formatting, `setup_logging` installs that behavior globally, and `setup_module_logging` provides isolated behavior for a named subsystem. Together, they improve observability without participating in source parsing, dependency resolution, or graph construction.
