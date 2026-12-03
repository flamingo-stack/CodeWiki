# Frontend Background And Cache

The Frontend Background And Cache module coordinates asynchronous documentation-generation jobs and persists generated results for reuse. It combines the `BackgroundWorker`, which owns job execution and lifecycle state, with the `CacheManager`, which indexes documentation paths by repository URL and enforces expiration.

## Purpose

The module provides the web application with a durable boundary between request handling and long-running documentation generation. A job can be queued without blocking the caller, restored after a process restart when it completed successfully, served directly from cache when its repository is still fresh, or regenerated when the cache has expired.

## Architecture Overview

```mermaid
flowchart LR
    Routes["Frontend Routes"] --> Worker["Background Worker"]
    Worker --> Queue["Processing Queue"]
    Worker --> Cache["Cache Manager"]
    Worker --> GitHub["GitHub Repository Processor"]
    Worker --> Generator["Documentation Generator"]
    Worker --> Models["Frontend Models"]
    Cache --> CacheIndex["cache_index.json"]
    Worker --> JobsFile["jobs.json"]
    Generator --> Docs["Generated Documentation"]
    Cache --> Docs
```

`BackgroundWorker` is the orchestration boundary. It receives a `JobStatus`, places its identifier on a bounded queue, and processes jobs on a daemon thread. `CacheManager` is used before cloning and generation, then updated after successful generation. Job metadata is persisted separately from the cache index so operational status and generated artifacts remain independently recoverable.

## Sub-Modules

- [Background Worker](background_worker.md) — manages the worker thread, job queue, lifecycle transitions, repository cloning, documentation generation, persistence, and cleanup.
- [Cache Manager](cache_manager.md) — hashes repository URLs, stores cache metadata, validates freshness, updates access timestamps, and removes expired entries.

## End-to-End Job Flow

```mermaid
flowchart TD
    Submit["Submit Job"] --> Enqueue["Store Job And Enqueue Identifier"]
    Enqueue --> Process["Worker Processes Job"]
    Process --> Lookup["Look Up Cached Documentation"]
    Lookup --> Cached{{"Fresh Cache Entry?"}}
    Cached -->|"Yes"| CompleteCache["Mark Completed From Cache"]
    Cached -->|"No"| Clone["Clone Repository"]
    Clone --> Configure["Create Generation Configuration"]
    Configure --> Generate["Run Documentation Generator"]
    Generate --> SaveCache["Add Documentation To Cache"]
    SaveCache --> Complete["Mark Job Completed"]
    Clone --> Failure["Mark Job Failed"]
    Configure --> Failure
    Generate --> Failure
    CompleteCache --> Persist["Persist Job Statuses"]
    Complete --> Persist
    Failure --> Cleanup["Remove Temporary Repository"]
    Persist --> Cleanup
```

## Job Lifecycle

A job is initially stored in the worker's in-memory status dictionary and queued by identifier. During processing, the worker sets the status to `processing`, records `started_at`, assigns the configured main model, and updates human-readable progress text. A successful cache hit or generated result changes the status to `completed`; exceptions change it to `failed` and store the exception text in `error_message`.

The queue is bounded by `WebAppConfig.QUEUE_SIZE`. The worker uses a daemon thread and polls while `running` is true. Calling `stop()` prevents further loop iterations, but does not forcibly interrupt a job already being processed.

## Persistence And Recovery

The worker stores completed job records in `jobs.json` beneath `WebAppConfig.CACHE_DIR`. On startup, only jobs whose persisted status is `completed` are restored, avoiding rehydration of potentially inconsistent in-progress work. If the jobs file is absent, the worker reconstructs completed job records from cache entries and derives a job identifier from GitHub repository metadata.

`CacheManager` stores its independent index in `cache_index.json`. Each entry contains the original repository URL, a truncated SHA-256 URL hash, the generated documentation path, and creation and access timestamps. Corrupt cache-index JSON is renamed with a timestamp suffix before the in-memory index is reset.

## Cache Semantics

Cache identity is based on the repository URL, not on a commit identifier or repository contents. An entry is fresh while its age is less than `WebAppConfig.CACHE_EXPIRY_DAYS`. A successful lookup updates `last_accessed` and persists the index. An expired lookup removes the index entry before returning a miss. `cleanup_expired_cache()` applies the same age policy to all entries, but removes metadata only; artifact-directory deletion is not performed by `CacheManager`.

## Failure And Cleanup Boundaries

Repository cloning, configuration creation, documentation generation, cache persistence, and status persistence occur inside the worker's job-level exception boundary. A failure records the error and marks the job as failed. Temporary repository content is removed in the `finally` block with an external `rm -rf` subprocess. Cleanup errors are logged separately so they do not replace the original job failure.

## Configuration And Collaborators

The module reads runtime defaults from `WebAppConfig`, including the temporary directory, cache directory, queue capacity, and cache lifetime. It uses frontend model types for job and cache records, `GitHubRepoProcessor` for repository metadata and cloning, `DocumentationGenerator` for asynchronous documentation generation, and the shared file manager for JSON persistence. The exact behavior of those collaborators belongs to their respective modules in the module tree.

## Operational Considerations

- Cache and job indexes are JSON files and are rewritten as whole documents; concurrent writers are not coordinated by this module.
- The worker's in-memory job dictionary is the immediate source for status reads, while disk persistence is focused on completed jobs.
- Cache freshness is determined by `created_at`; `last_accessed` is observational and does not extend the expiration window.
- A cache hit requires the returned documentation path to exist before the worker treats it as a completed result.
- The worker creates a new asyncio event loop for each generation job and closes it after the generator finishes.
