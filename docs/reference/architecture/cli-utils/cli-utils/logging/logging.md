# Logging

The Logging sub-module provides the terminal output boundary for Cli Utils. It defines `CLILogger`, the `quiet_third_party_loggers` policy, and the `create_logger` factory.

## Responsibilities

- Emit plain, colored, and symbol-prefixed CLI messages through Click.
- Keep debug output opt-in through the `verbose` flag.
- Route errors to standard error.
- Cap noisy `httpx`, `openai`, `openai._base_client`, and `anthropic` loggers at `WARNING` when a logger is created.
- Report elapsed time from logger construction.

## Components

### `CLILogger`

`CLILogger(verbose=False)` stores the verbosity setting and a creation timestamp. `debug` emits a timestamped cyan, dim message only when verbose mode is enabled. `info`, `success`, `warning`, and `error` emit standard status messages; errors use Click's error stream. `step` uses an arrow by default or `[step/total]` when both counters are supplied. `elapsed_time` returns whole seconds or whole minutes plus seconds.

### Logger Factory

`create_logger(verbose=False)` first calls `quiet_third_party_loggers()` and then returns a configured `CLILogger`. This keeps logging configuration explicit at CLI setup time instead of causing side effects on import. The quieting helper accepts a numeric logging level when callers need a threshold other than `WARNING`.

## Output Flow

```mermaid
flowchart TD
    Command["CLI Command"] --> Factory["create_logger"]
    Factory --> Quiet["Quiet Third-Party Loggers"]
    Factory --> Logger["CLILogger"]
    Logger --> Click["Click Output"]
    Click --> Standard["Standard Output"]
    Click --> Error["Standard Error"]
```

## Integration Notes

Use one logger near command startup and reuse it for milestones and diagnostics. Logging does not catch exceptions, choose exit codes, persist events, or coordinate concurrent writers. The progress sub-module owns aggregate progress and progress-bar lifecycles.

```python
from codewiki.cli.utils.logging import create_logger

logger = create_logger(verbose=verbose)
logger.step("Analyzing dependencies", step=1, total=3)
logger.success("Analysis complete")
```
