# Cli Utils

The Cli Utils module provides the terminal-facing observability layer for CodeWiki's command-line workflows. It combines structured, colorized messages with weighted phase progress and module-level generation feedback, so long-running documentation runs remain understandable in both interactive terminals and CI logs.

## Purpose and Scope

Cli Utils is intentionally focused on presentation and timing rather than orchestration. It does not perform dependency analysis, generate documentation, or persist job state. Instead, it gives CLI callers reusable primitives for:

- Reporting informational, success, warning, error, debug, and step messages.
- Suppressing noisy third-party HTTP and SDK loggers when a CLI logger is created.
- Tracking weighted workflow stages and estimating remaining time.
- Showing module-by-module progress, including whether a module came from cache.

The module contains two implementation areas, each documented in its own sub-module reference:

- [Logging](cli-utils/logging/logging.md) — `CLILogger`, logger construction, elapsed-time formatting, and third-party logger quieting.
- [Progress](cli-utils/progress/progress.md) — `ProgressTracker` for weighted phases and `ModuleProgressBar` for module generation.

## Architecture Overview

Cli Utils sits between command-line workflows and Click's terminal output primitives. Workflow code supplies events and progress values; the utilities normalize those events into human-readable output.

```mermaid
flowchart LR
    Workflow["CLI Workflow"] --> Logger["CLILogger"]
    Workflow --> Tracker["ProgressTracker"]
    Workflow --> Modules["ModuleProgressBar"]
    Logger --> Click["Click Terminal Output"]
    Tracker --> Click
    Modules --> Click
    Logger --> Noise["Third-Party Logger Levels"]
```

## Runtime Responsibilities

### Logging Flow

A caller normally creates a logger through `create_logger`. Creation applies warning-level caps to the noisy `httpx`, OpenAI, and Anthropic logger names, then returns a `CLILogger` configured for normal or verbose output. Message methods use Click directly, keeping colors and stderr routing close to the presentation boundary.

```mermaid
sequenceDiagram
    participant Command as "CLI Command"
    participant Factory as "Logger Factory"
    participant Logger as "CLILogger"
    participant Click as "Click Output"

    Command->>Factory: create_logger(verbose)
    Factory->>Factory: Cap noisy SDK loggers
    Factory-->>Command: Return CLILogger
    Command->>Logger: Emit status message
    Logger->>Click: Render colored terminal output
```

### Progress Flow

A documentation run can use `ProgressTracker` for its five broad phases and `ModuleProgressBar` for the finer-grained generation loop. The tracker calculates overall progress using stage weights, while the module bar reports each completed module and marks cached work distinctly in verbose mode.

```mermaid
flowchart TD
    Start["Start Documentation Run"] --> Analysis["Dependency Analysis, 40%"]
    Analysis --> Clustering["Module Clustering, 20%"]
    Clustering --> Generation["Documentation Generation, 30%"]
    Generation --> Html["HTML Generation, 5%"]
    Html --> Finalization["Finalization, 5%"]
    Generation --> ModuleBar["Module Progress Bar"]
    ModuleBar --> Cache["Cached or Generating Status"]
```

## Integration Guidance

Use the logging utilities for discrete events and the progress utilities for continuous work:

1. Create one CLI logger at command startup and select verbose mode from the command options.
2. Start each major workflow phase with `ProgressTracker.start_stage`.
3. Feed normalized progress values between `0.0` and `1.0` to `update_stage`, then call `complete_stage`.
4. Create a `ModuleProgressBar` around module generation, call `update` once per module, and always call `finish` when processing ends.
5. Use the tracker for overall timing and the module bar for local generation status rather than duplicating terminal output in callers.

## Behavioral Notes

- `CLILogger.debug` and detailed progress messages are silent unless verbose mode is enabled.
- Errors are written to stderr; other message types use standard Click output.
- `ProgressTracker` clamps stage progress to the valid range and returns no ETA until measurable progress exists.
- Overall progress is based on the configured stage weights, not on the number of stages alone.
- The non-verbose module bar enters a Click progress-bar context during construction and must be finished explicitly.
- HTML generation is represented as an optional weighted stage, even when a particular command does not execute it.

## Module Boundaries

Cli Utils is consumed by command-line orchestration and presentation code. The broader CLI model types define job and generation data, while CLI adapters perform documentation and HTML generation; those neighboring responsibilities are outside this module's implementation boundary. For those consumers, treat Cli Utils as a side-effecting terminal presentation layer with no domain-data ownership.
