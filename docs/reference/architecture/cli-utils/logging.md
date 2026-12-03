# Logging

The Logging module provides the command-line output abstraction used by CodeWiki CLI workflows. It combines a small, user-facing `CLILogger` with a factory that suppresses noisy third-party HTTP and SDK messages before returning a configured logger.

The module is implemented in `codewiki/cli/utils/logging.py`. Its design keeps presentation concerns at the CLI boundary: application code can report debug information, progress steps, warnings, errors, and successful operations without managing timestamps, colors, prefixes, or output streams directly.

## Purpose And Scope

Logging has four responsibilities:

- Provide a consistent, human-readable CLI vocabulary through `CLILogger`.
- Hide debug messages unless verbose mode is enabled.
- Format common statuses with colors and symbols.
- Reduce request-level noise from selected third-party loggers when a CLI logger is created.

The module is intentionally lightweight. It does not configure global handlers, write log files, persist structured events, or expose a replacement for Python's `logging` API. The standard logging package is used only to control the verbosity of selected third-party logger names.

## Architecture Overview

```mermaid
flowchart TD
    CliCommand["CLI Command"] --> LoggerFactory["create_logger()"]
    LoggerFactory --> NoiseControl["quiet_third_party_loggers()"]
    NoiseControl --> PythonLogging["Python Logging Registry"]
    LoggerFactory --> LoggerInstance["CLILogger"]
    LoggerInstance --> ClickOutput["Click Console Output"]
    ClickOutput --> Stdout["Standard Output"]
    ClickOutput --> Stderr["Standard Error"]
```

`create_logger()` is the normal entry point. It first caps the configured third-party loggers at `WARNING`, then returns a `CLILogger` whose `verbose` setting controls debug output. All visible formatting is delegated to Click's `echo` and `secho` functions.

## Components

### CLILogger

`CLILogger` is the stateful presentation object for CLI messages. It stores:

- `verbose`: whether debug messages should be emitted.
- `start_time`: the local timestamp captured when the instance is created.

The timestamp is used only by `elapsed_time()`. Each debug message obtains a fresh current timestamp, so debug output reflects the time at which the message was emitted rather than the logger creation time.

### quiet_third_party_loggers

`quiet_third_party_loggers(level=logging.WARNING)` applies the supplied level to four named Python loggers:

- `httpx`
- `openai`
- `openai._base_client`
- `anthropic`

The default prevents routine request-level `INFO` messages from overwhelming CLI output. The function changes logger levels only when explicitly called. Importing the module does not itself alter logging configuration.

### create_logger

`create_logger(verbose=False)` is the factory for CLI logging. Its sequence is deliberately small:

1. Call `quiet_third_party_loggers()` with the default warning threshold.
2. Construct `CLILogger(verbose=verbose)`.
3. Return the configured instance.

This gives CLI entry points one place to establish the output policy while keeping import-time behavior side-effect free.

## Message Levels And Formats

| Method | Output Condition | Format | Stream | Color |
| --- | --- | --- | --- | --- |
| `debug(message)` | Only when `verbose` is true | `[HH:MM:SS] message` | Standard output | Cyan, dim |
| `info(message)` | Always | `message` | Standard output | Default |
| `success(message)` | Always | `✓ message` | Standard output | Green |
| `warning(message)` | Always | `⚠️  message` | Standard output | Yellow |
| `error(message)` | Always | `✗ message` | Standard error | Red |
| `step(message)` | Always | `→ message` | Standard output | Blue, bold |
| `step(message, step, total)` | Always | `[step/total] message` | Standard output | Blue, bold |

The methods accept a message string and do not return a value. They are intended for immediate terminal presentation rather than for later inspection or machine parsing.

## Output Flow

```mermaid
flowchart LR
    Message["CLI Message"] --> Method{{"CLILogger Method"}}
    Method -->|"debug()"| VerboseCheck{{"Verbose Enabled?"}}
    VerboseCheck -->|"No"| Suppressed["No Output"]
    VerboseCheck -->|"Yes"| DebugFormat["Timestamp, Cyan, Dim"]
    Method -->|"info()"| PlainFormat["Plain Text"]
    Method -->|"success()"| SuccessFormat["Check Mark, Green"]
    Method -->|"warning()"| WarningFormat["Warning Symbol, Yellow"]
    Method -->|"error()"| ErrorFormat["Cross, Red"]
    Method -->|"step()"| StepFormat["Arrow Or Step Counter, Blue"]
    DebugFormat --> Stdout["Standard Output"]
    PlainFormat --> Stdout
    SuccessFormat --> Stdout
    WarningFormat --> Stdout
    StepFormat --> Stdout
    ErrorFormat --> Stderr["Standard Error"]
```

The only conditional message method is `debug()`. The other presentation methods always call Click. `error()` is the exception: it explicitly routes output to standard error through Click's `err=True` option.

## Processing Steps

`step()` supports both known and unknown progress totals:

- When both `step` and `total` are provided, the prefix is `[step/total]`.
- When either value is absent, the prefix is `→`.

The method does not validate numeric ranges. For example, it does not enforce that `step` is positive or that `step` is less than or equal to `total`; callers are responsible for supplying meaningful values.

The Logging module does not draw progress bars or track a collection of tasks. Those responsibilities belong to the CLI progress functionality. Logging can present a single progress-like message, while progress tracking can manage repeated updates and aggregate state.

## Elapsed Time Measurement

`elapsed_time()` calculates the difference between the current local time and `start_time` using `datetime` values. It returns a compact string:

- Less than one minute: `Ns`, such as `42s`.
- One minute or longer: `Nm Ns`, such as `2m 7s`.

The method reports whole minutes and whole seconds. Sub-second precision is discarded, and hours are represented as accumulated minutes rather than a separate hour field.

```mermaid
flowchart TD
    LoggerCreated["CLILogger Created"] --> StartTime["Capture start_time"]
    StartTime --> ElapsedCall["Call elapsed_time()"]
    ElapsedCall --> Difference["Current Time Minus start_time"]
    Difference --> MinutesCheck{{"At Least One Minute?"}}
    MinutesCheck -->|"No"| SecondsOnly["Return Whole Seconds"]
    MinutesCheck -->|"Yes"| MinutesAndSeconds["Return Whole Minutes And Seconds"]
```

## Logger Noise Control

The third-party logger policy is applied at factory time rather than at module import time. This distinction matters because import-time configuration would affect every importer, including code that never creates a CLI logger. With the current design, the policy is established at an explicit CLI setup boundary.

```mermaid
sequenceDiagram
    participant Command as CLI Command
    participant Factory as create_logger()
    participant Quiet as quiet_third_party_loggers()
    participant Registry as Python Logging Registry
    participant Logger as CLILogger
    Command->>Factory: Request logger with verbose flag
    Factory->>Quiet: Apply default WARNING threshold
    Quiet->>Registry: Set levels for HTTP and SDK loggers
    Registry-->>Quiet: Levels updated
    Factory->>Logger: Construct logger
    Logger-->>Factory: Configured CLILogger
    Factory-->>Command: Return logger
```

The policy is a cap for the selected named loggers, not a general application-wide logging configuration. Other logger names retain their existing settings. Passing a different integer level to `quiet_third_party_loggers()` allows callers or tests to apply another threshold explicitly.

## Typical Usage

A CLI command should normally create one logger near the start of its operation and reuse it for the remainder of the run.

```python
from codewiki.cli.utils.logging import create_logger

logger = create_logger(verbose=verbose)
logger.info("Starting documentation generation")
logger.step("Analyzing dependencies", step=1, total=3)
logger.success("Dependency analysis complete")
logger.debug("Resolved all configured providers")
```

Error messages are displayed on standard error, which allows users and automation to separate failures from normal progress output.

```python
try:
    generate_documentation()
except RuntimeError as exc:
    logger.error(str(exc))
    raise
```

The example assumes that `verbose` and `generate_documentation()` are supplied by the surrounding CLI command. Logging does not catch exceptions or determine process exit codes.

## Lifecycle And Responsibilities

```mermaid
flowchart TD
    Start["CLI Operation Starts"] --> Factory["Create Logger"]
    Factory --> ConfigureNoise["Cap Selected Third Party Loggers"]
    ConfigureNoise --> ReportStart["Report Info Or First Step"]
    ReportStart --> Work["Run CLI Work"]
    Work -->|"Diagnostic Detail"| Debug["Emit Debug If Verbose"]
    Work -->|"Milestone"| Status["Emit Step, Success, Or Warning"]
    Work -->|"Failure"| Failure["Emit Error To Standard Error"]
    Work --> Complete["Report Elapsed Time If Needed"]
    Complete --> Finish["CLI Operation Ends"]
```

The module reports events but does not orchestrate work. Callers decide when an operation starts, which milestones matter, whether to expose elapsed time, and how failures are propagated.

## Dependencies And Integration Boundaries

The module uses the following runtime dependencies:

- Python `logging` for named third-party logger level control.
- Python `datetime` for creation timestamps, debug timestamps, and elapsed-time calculations.
- Python `typing.Optional` for optional step counters.
- Click for terminal output, color styling, bold styling, and standard-error routing.

The module does not depend on the progress tracker, model layer, agent orchestration, or documentation-generation logic. Those components may call Logging, but Logging remains unaware of their domain objects and workflow state.

## Operational Considerations

### Verbose Mode

Verbose mode is opt-in through `create_logger(verbose=True)` or direct construction of `CLILogger(verbose=True)`. It affects only calls to `debug()`. It does not change the third-party logger threshold, which is configured independently by `quiet_third_party_loggers()`.

### Terminal Behavior

Click controls color and terminal output behavior. In non-interactive environments, Click may adapt color handling according to its own output settings. The Logging module does not force ANSI escape sequences or provide a separate non-terminal formatter.

### Unicode Symbols

Success, warning, and error messages include Unicode symbols. Environments with limited font or encoding support may render those symbols differently, but the module does not provide alternate ASCII prefixes.

### Threading And Concurrency

`CLILogger` stores mutable instance state only for the verbose flag and start time. It does not synchronize output, queue messages, or provide correlation identifiers. Concurrent callers should coordinate output if message ordering is important.

### Testing Guidance

Tests can verify behavior by capturing Click output and checking:

- Debug output is absent when verbose mode is disabled.
- Debug output contains a time-shaped prefix when verbose mode is enabled.
- Errors are written to standard error.
- Step counters use `[step/total]`, while incomplete counters use `→`.
- `elapsed_time()` formats minute and second boundaries correctly.
- `create_logger()` invokes the third-party quieting policy before returning a logger.

Because the third-party logger names are stored in a private module constant, tests that need to inspect the complete policy should exercise the actual named loggers or patch `logging.getLogger` while calling `quiet_third_party_loggers()`.

## Design Summary

Logging provides a focused boundary between CLI workflows and terminal presentation. `CLILogger` supplies consistent status methods and elapsed-time reporting, `quiet_third_party_loggers()` prevents high-volume SDK chatter, and `create_logger()` combines both behaviors at an explicit setup point. The result is readable default output with optional diagnostics, without imposing a broader logging framework on the rest of CodeWiki.
