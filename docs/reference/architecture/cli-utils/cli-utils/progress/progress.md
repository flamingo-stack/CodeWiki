# Progress

The Progress sub-module gives Cli Utils two levels of terminal feedback: weighted pipeline progress through `ProgressTracker` and module-count progress through `ModuleProgressBar`.

## `ProgressTracker`

`ProgressTracker` models five weighted stages:

| Stage | Weight |
| --- | ---: |
| Dependency Analysis | 40% |
| Module Clustering | 20% |
| Documentation Generation | 30% |
| HTML Generation | 5% |
| Finalization | 5% |

`start_stage` resets the current stage and prints its name. `update_stage` clamps progress to `0.0` through `1.0`; verbose mode may print an update message. `complete_stage` marks the stage complete and, in verbose mode, reports its duration. `get_overall_progress` sums completed weights and the weighted current-stage progress. `get_eta` estimates remaining wall-clock time and returns `None` before progress begins.

## `ModuleProgressBar`

`ModuleProgressBar(total_modules, verbose=False)` reports each processed module. Non-verbose mode enters a Click progress bar immediately, while verbose mode prints one line per update and identifies cached modules with `✓ (cached)` or generated modules with `⟳ (generating)`. Every `update` increments the count. `finish` exits and clears the Click bar and should be called in cleanup paths.

## Progress Flow

```mermaid
flowchart TD
    Workflow["CLI Workflow"] --> Tracker["ProgressTracker"]
    Tracker --> Stage["Weighted Stage Progress"]
    Workflow --> Modules["ModuleProgressBar"]
    Modules --> Cache["Cached Or Generating Status"]
    Stage --> Terminal["Click Terminal Output"]
    Cache --> Terminal
```

## Lifecycle Guidance

```python
tracker = ProgressTracker(verbose=verbose)
tracker.start_stage(1)
# Update while dependency analysis runs.
tracker.update_stage(0.5, "Resolving dependencies")
tracker.complete_stage()

bar = ModuleProgressBar(total_modules=len(modules), verbose=verbose)
try:
    for module in modules:
        generate_module(module)
        bar.update(module.name, cached=module.from_cache)
finally:
    bar.finish()
```

## Boundaries And Caveats

The sub-module does not run pipeline work, validate stage numbers, validate module totals, persist progress, or catch workflow exceptions. Its ETA is an estimate based on elapsed wall-clock time and weighted progress. HTML generation is represented as a stage even when a caller chooses to skip it, so callers should keep transitions consistent with the configured model.
