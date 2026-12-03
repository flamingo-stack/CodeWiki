# Progress

The Progress module provides terminal feedback for long-running CodeWiki CLI workflows. It exposes two complementary components:

- `ProgressTracker` reports weighted pipeline stages and estimates remaining time.
- `ModuleProgressBar` reports module-by-module documentation generation, including cache hits.

The module is a presentation-layer utility. It does not execute pipeline work, persist state, or determine whether a module is complete. Calling code owns the workflow and supplies progress updates.

## Purpose And Scope

The Progress module makes CLI execution observable without coupling progress reporting to dependency analysis, module clustering, documentation generation, HTML generation, or finalization logic. It supports two levels of feedback:

1. **Pipeline-level progress** — broad phases with weighted overall completion and an ETA.
2. **Module-level progress** — individual module completions shown through either a compact Click progress bar or verbose log-style lines.

The module writes directly through Click's terminal output facilities. Its only non-standard runtime dependency in the provided implementation is Click; time measurement and optional values use Python's standard library.

## Architecture Overview

```mermaid
flowchart TD
    Workflow["CLI Workflow"] --> Tracker["ProgressTracker"]
    Workflow --> ModuleBar["ModuleProgressBar"]
    Tracker --> StageOutput["Click Stage Output"]
    Tracker --> Eta["Weighted Progress And ETA"]
    ModuleBar --> CompactOutput["Click Progress Bar"]
    ModuleBar --> VerboseOutput["Module Status Lines"]
    StageOutput --> Terminal["Terminal"]
    CompactOutput --> Terminal
    VerboseOutput --> Terminal
```

`ProgressTracker` and `ModuleProgressBar` are independent. A workflow may use either component or both: the tracker communicates the position in the overall pipeline, while the module bar communicates progress inside documentation generation.

## Component Relationships

```mermaid
classDiagram
    class ProgressTracker {
        +STAGE_WEIGHTS
        +STAGE_NAMES
        +total_stages
        +current_stage
        +stage_progress
        +start_stage(stage, description)
        +update_stage(progress, message)
        +complete_stage(message)
        +get_overall_progress()
        +get_eta()
        -_format_elapsed()
    }

    class ModuleProgressBar {
        +total_modules
        +current_module
        +verbose
        +bar
        +update(module_name, cached)
        +finish()
    }

    ProgressTracker ..> Click : writes terminal output
    ModuleProgressBar ..> Click : creates progress bar and output
```

## Pipeline Progress Tracking

### Stage Model

`ProgressTracker` models a five-stage pipeline with fixed weights:

| Stage | Name | Weight |
| ---: | --- | ---: |
| 1 | Dependency Analysis | 40% |
| 2 | Module Clustering | 20% |
| 3 | Documentation Generation | 30% |
| 4 | HTML Generation | 5% |
| 5 | Finalization | 5% |

The weights sum to 100%. HTML Generation is described as optional, but its weight remains part of the configured model. Callers that skip that stage should account for the resulting progress behavior when choosing their workflow transitions.

### Lifecycle

A typical lifecycle is:

```mermaid
sequenceDiagram
    participant Workflow as CLI Workflow
    participant Tracker as ProgressTracker
    participant Terminal as Terminal

    Workflow->>Tracker: Construct tracker
    Workflow->>Tracker: start_stage(1)
    Tracker-->>Terminal: Print stage header
    Workflow->>Tracker: update_stage(progress, message)
    Tracker-->>Terminal: Print verbose message when enabled
    Workflow->>Tracker: complete_stage(message)
    Tracker-->>Terminal: Print completion and duration when verbose
    Workflow->>Tracker: start_stage(2)
    Tracker-->>Terminal: Print next stage header
    Workflow->>Tracker: get_overall_progress()
    Tracker-->>Workflow: Return weighted progress
    Workflow->>Tracker: get_eta()
    Tracker-->>Workflow: Return estimated remaining time
```

### Initialization

The constructor accepts `total_stages`, which defaults to `5`, and `verbose`, which defaults to `False`. It initializes:

- `current_stage` to `0`.
- `stage_progress` to `0.0`.
- `start_time` and `current_stage_start` to the current wall-clock time.
- `verbose` to the supplied output mode.

The stage names and weights remain class-level configuration. `total_stages` changes the displayed denominator, but does not alter the fixed weight tables.

### Starting A Stage

`start_stage(stage, description)` resets the current stage progress and records a new stage start time. The default description comes from `STAGE_NAMES`; an explicit description overrides it.

Non-verbose output prints a concise line such as:

```text
[1/5] Dependency Analysis
```

Verbose output adds elapsed time and the word `Phase`:

```text
[00:12] Phase 1/5: Dependency Analysis
```

The method does not validate that the stage is within the documented range. Unknown stage numbers receive a fallback label such as `Stage 6` and contribute no weighted progress unless the class tables are extended.

### Updating A Stage

`update_stage(progress, message)` clamps the supplied progress value to the inclusive range from `0.0` through `1.0`:

- Values below `0.0` become `0.0`.
- Values above `1.0` become `1.0`.
- Values in range are stored unchanged.

A message is emitted only when verbose mode is enabled and a message was supplied. Calling `update_stage` does not automatically print a percentage in non-verbose mode; it primarily updates state for later calls to `get_overall_progress()` and `get_eta()`.

### Completing A Stage

`complete_stage(message)` sets the current stage progress to `1.0`. In verbose mode it prints the stage name, elapsed stage duration to one decimal place, and an optional completion message. In non-verbose mode it only updates internal state.

### Calculating Overall Progress

`get_overall_progress()` combines completed stage weights with the weighted progress of the current stage:

```text
completed_weight = sum(weights for stages before current_stage)
current_weight = weight(current_stage) * stage_progress
overall_progress = completed_weight + current_weight
```

For example, halfway through Documentation Generation, stages 1 and 2 contribute `0.60`, and half of stage 3 contributes `0.15`, producing overall progress of `0.75`.

Before a stage is started, `current_stage` is `0`, so the result is `0.0`. Once all five stages have been completed, the result is `1.0`.

### Estimating Remaining Time

`get_eta()` uses elapsed wall-clock time and the current weighted progress:

```text
estimated_total = elapsed / overall_progress
remaining = estimated_total - elapsed
```

It returns `None` when progress is zero because no estimate can be derived. Otherwise, it formats the remaining time as seconds, minutes and seconds, or hours and minutes. If the calculated remaining time is negative, it returns `< 1 min`.

The estimate is intentionally simple. It assumes that the observed average rate applies to the remaining weighted work, so early estimates may vary significantly when stages have different real-world runtimes.

## Module-Level Progress

`ModuleProgressBar` tracks how many modules have been processed out of a known total. It is intended for the module generation portion of the broader workflow.

### Output Modes

The constructor accepts `total_modules` and `verbose`.

- In non-verbose mode, it immediately creates and enters a Click progress bar configured with the label `Generating modules`, ETA display, and percentage display.
- In verbose mode, it does not create a Click progress bar. It emits one line per update instead.

The progress bar is entered during construction rather than lazily during the first update. This means construction itself begins the terminal progress-bar lifecycle.

### Updating A Module

`update(module_name, cached=False)` increments `current_module` exactly once for every call. In verbose mode it prints one of these statuses:

```text
[1/3] example... ⟳ (generating)
[2/3] cached-example... ✓ (cached)
```

In non-verbose mode, the module name and cache status are not printed by the component; the underlying Click bar advances by one position.

The component does not compare `current_module` with `total_modules`, validate module names, or prevent updates after the total is reached. The caller is responsible for invoking `update` once per processed module.

### Finishing The Bar

`finish()` exits the Click progress-bar context and clears the stored bar reference. In verbose mode there is no underlying bar, so `finish()` is a no-op.

For non-verbose workflows, callers should always invoke `finish()` after processing, including error-handling paths where cleanup is required. The method is idempotent after the bar reference has been cleared.

## End-To-End Process Flow

```mermaid
flowchart TD
    Start["Start CLI Workflow"] --> CreateTracker["Create ProgressTracker"]
    CreateTracker --> StartAnalysis["Start Dependency Analysis"]
    StartAnalysis --> UpdateAnalysis["Update Stage Progress"]
    UpdateAnalysis --> CompleteAnalysis["Complete Dependency Analysis"]
    CompleteAnalysis --> StartClustering["Start Module Clustering"]
    StartClustering --> CompleteClustering["Complete Module Clustering"]
    CompleteClustering --> CreateBar["Create ModuleProgressBar"]
    CreateBar --> ProcessModule["Process Next Module"]
    ProcessModule --> UpdateBar["Update Module Progress"]
    UpdateBar --> MoreModules{{"More Modules?"}}
    MoreModules -->|"Yes"| ProcessModule
    MoreModules -->|"No"| FinishBar["Finish ModuleProgressBar"]
    FinishBar --> CompleteDocs["Complete Documentation Generation"]
    CompleteDocs --> OptionalHtml{{"HTML Generation Enabled?"}}
    OptionalHtml -->|"Yes"| Html["Run HTML Generation"]
    OptionalHtml -->|"No"| Finalize["Run Finalization"]
    Html --> Finalize
    Finalize --> Done["Workflow Complete"]
```

## Integration With CLI Utilities

The Progress module belongs to the CLI utilities layer. It complements the neighboring logging utility rather than replacing it:

- Progress output communicates workflow state and completion estimates.
- Logging output communicates diagnostic, informational, warning, and error events.
- Verbose progress messages use Click output directly and should remain concise enough for terminal use.

The module does not depend on the logging component, and the provided implementation contains no dependency on the CLI core, models, agent orchestration, dependency analysis, or documentation-generation components. Those workflow layers can call the Progress APIs without the Progress module needing to know their internal data structures.

## API Reference

### `ProgressTracker`

| Member | Description |
| --- | --- |
| `__init__(total_stages=5, verbose=False)` | Initializes stage state and timing. |
| `start_stage(stage, description=None)` | Selects a stage, resets its progress, and prints its header. |
| `update_stage(progress, message=None)` | Clamps and stores stage progress; optionally prints a verbose message. |
| `complete_stage(message=None)` | Marks the current stage complete and optionally reports its duration. |
| `get_overall_progress()` | Returns weighted progress from `0.0` through `1.0`. |
| `get_eta()` | Returns a formatted estimate, or `None` before progress begins. |
| `_format_elapsed()` | Formats total elapsed time as `MM:SS`. |

### `ModuleProgressBar`

| Member | Description |
| --- | --- |
| `__init__(total_modules, verbose=False)` | Initializes module counts and, when appropriate, enters a Click progress bar. |
| `update(module_name, cached=False)` | Records one processed module and reports its status in verbose mode. |
| `finish()` | Exits and clears the non-verbose Click progress bar. |

## Operational Considerations

### Timing Behavior

Both elapsed-time calculations use `time.time()`, which is wall-clock time. System clock adjustments can affect durations and ETA values. The component does not use monotonic timing or persist timing data between runs.

### Output Behavior

Output is written synchronously through Click. The module does not return rendered progress text, expose event callbacks, or provide structured progress records. Consumers that need machine-readable status should maintain that status separately.

### Error Handling

The Progress module does not catch exceptions from Click, the workflow, or module processing. A caller should arrange cleanup of `ModuleProgressBar` when processing fails so that an active terminal bar does not remain open.

### Caching Semantics

The `cached` flag affects only the verbose status marker. Cached and generated modules each advance the module count by one and contribute equally to the displayed module total.

## Usage Pattern

The following example illustrates the intended orchestration pattern without coupling the utility to a specific pipeline implementation:

```python
tracker = ProgressTracker(verbose=verbose)
tracker.start_stage(1)
# Run dependency analysis and call tracker.update_stage(...) as work advances.
tracker.complete_stage()

module_bar = ModuleProgressBar(total_modules=len(modules), verbose=verbose)
try:
    for module in modules:
        generate_module(module)
        module_bar.update(module.name, cached=module.from_cache)
finally:
    module_bar.finish()

tracker.start_stage(3)
tracker.complete_stage()
```

In a real workflow, stage transitions should reflect the actual pipeline order, and module-bar cleanup should be protected with `try` and `finally` when non-verbose output is enabled.

## Design Summary

The Progress module deliberately keeps state small and responsibilities narrow. `ProgressTracker` provides weighted, time-based pipeline feedback, while `ModuleProgressBar` provides count-based module feedback. Together they give CLI users both a high-level estimate and a concrete view of documentation generation without introducing workflow-specific dependencies into the CLI utilities layer.
