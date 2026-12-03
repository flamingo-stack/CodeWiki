# Background Worker

The Background Worker module runs repository documentation-generation jobs outside the web request path. It maintains an in-memory job registry, accepts job identifiers through a bounded queue, reuses cached documentation when possible, clones repositories into temporary storage, invokes the documentation-generation pipeline, records the result, and removes temporary checkout data.

The implementation is centered on `BackgroundWorker` in `codewiki/src/fe/background_worker.py`. It coordinates the frontend job model and cache with GitHub repository processing and the backend documentation generator, but it does not itself analyze source code or call a language model.

## Purpose and Responsibilities

The Background Worker provides five related responsibilities:

- **Job admission:** Store a `JobStatus` object and enqueue its identifier in a bounded queue.
- **Worker lifecycle:** Start one daemon thread and keep it running until `stop()` clears the running flag.
- **Job execution:** Process cache lookup, repository cloning, configuration construction, documentation generation, result caching, and cleanup.
- **Status visibility:** Expose individual and aggregate job status through read methods.
- **Persistence and recovery:** Persist job records to `jobs.json` and reconstruct completed jobs from cache entries when the job file is absent.

It is deliberately a coordinator. `CacheManager` owns cache indexing and expiration, `GitHubRepoProcessor` owns URL parsing and cloning, `Config` resolves generation settings, and `DocumentationGenerator` owns dependency analysis and documentation creation.

## Architecture Overview

```mermaid
flowchart LR
    Caller["Web Application Caller"] --> Worker["Background Worker"]
    Worker --> Queue["Bounded Job Queue"]
    Queue --> Thread["Daemon Worker Thread"]
    Thread --> Cache["Cache Manager"]
    Thread --> GitHub["GitHub Repository Processor"]
    Thread --> Config["Web Job Configuration"]
    Config --> Generator["Documentation Generator"]
    Generator --> Output["Generated Documentation"]
    Cache --> CacheFiles["Cache Index and Documentation"]
    Worker --> JobFile["jobs.json"]
    Thread --> Temp["Temporary Repository Checkout"]
```

### Component Boundaries

| Component | Role in a Background Worker job |
| --- | --- |
| `BackgroundWorker` | Coordinates admission, execution, status transitions, persistence, and cleanup. |
| `JobStatus` | Carries the repository URL, lifecycle timestamps, progress text, result path, model, commit, and error information. |
| `CacheManager` | Resolves a repository URL to a valid documentation path, updates access metadata, and stores newly generated results. |
| `GitHubRepoProcessor` | Extracts repository metadata, creates clone URLs, and clones either a shallow default branch or a requested commit. |
| `Config.from_web_job` | Builds generation configuration from the cloned repository path and job-specific documentation directory. |
| `DocumentationGenerator` | Runs dependency-graph construction, module clustering, and leaf-to-parent documentation generation asynchronously. |
| `file_manager` | Reads and writes JSON status and cache files. |

## Runtime State

A `BackgroundWorker` instance contains the following state:

- `cache_manager`: The cache service supplied by the caller.
- `temp_dir`: Temporary checkout root, defaulting to `WebAppConfig.TEMP_DIR`.
- `running`: A Boolean lifecycle flag. It starts as `False`.
- `processing_queue`: A `Queue` whose maximum size is `WebAppConfig.QUEUE_SIZE`, currently 100 in the supplied configuration.
- `job_status`: An in-memory dictionary keyed by job ID.
- `jobs_file`: The status file at `WebAppConfig.CACHE_DIR/jobs.json`.

The queue contains job IDs rather than full job objects. The dictionary is therefore the authoritative in-process lookup for the object that will be processed.

## Job Lifecycle

A job normally moves through these states:

```mermaid
stateDiagram-v2
    [*] --> Queued: add_job()
    Queued --> Processing: worker dequeues ID
    Processing --> Completed: cache hit
    Processing --> Completed: generation succeeds
    Processing --> Failed: exception
    Completed --> [*]
    Failed --> [*]
```

`JobStatus` documents the expected values as `queued`, `processing`, `completed`, and `failed`. The worker does not validate the incoming status before enqueueing it; `add_job()` replaces the dictionary entry and places the ID in the queue.

### Status Fields

| Field | Meaning |
| --- | --- |
| `job_id` | Application-level identifier used as the dictionary key and temporary directory name. |
| `repo_url` | GitHub repository URL used for cache lookup and repository metadata extraction. |
| `status` | Current lifecycle state. |
| `created_at` | Time at which the job was created by the caller. |
| `started_at` | Set when processing begins. |
| `completed_at` | Set for successful and failed terminal processing. |
| `progress` | Human-readable stage description, such as cloning or generation. |
| `docs_path` | Absolute output path after a cache hit or successful generation. |
| `error_message` | Exception text for failed processing. |
| `main_model` | Set to the configured main model when processing starts. |
| `commit_id` | Optional commit passed to the repository processor. |

## Processing Flow

The worker thread polls the queue once per second when it is empty. When a job ID is available, it calls `_process_job()` synchronously. Because the worker owns one processing loop and does not create a thread per job, jobs are processed serially by one background thread.

```mermaid
flowchart TD
    Start["Worker Loop"] --> HasJob{{"Queue Has Job?"}}
    HasJob -->|"No"| Sleep["Sleep One Second"]
    Sleep --> Start
    HasJob -->|"Yes"| Lookup["Look Up Job Status"]
    Lookup --> Valid{{"Job Exists?"}}
    Valid -->|"No"| Start
    Valid -->|"Yes"| Mark["Mark Processing and Set Progress"]
    Mark --> CacheLookup["Check Documentation Cache"]
    CacheLookup --> CacheValid{{"Cached Path Exists?"}}
    CacheValid -->|"Yes"| CacheComplete["Mark Completed and Persist Status"]
    CacheValid -->|"No"| RepoInfo["Extract Repository Information"]
    CacheComplete --> Start
    RepoInfo --> Clone["Clone Repository"]
    Clone --> CloneOK{{"Clone Succeeds?"}}
    CloneOK -->|"No"| Failure["Record Failure"]
    CloneOK -->|"Yes"| BuildConfig["Build Web Job Configuration"]
    BuildConfig --> Generate["Run Documentation Generator"]
    Generate --> CacheResult["Add Documentation to Cache"]
    CacheResult --> Success["Mark Completed and Persist Status"]
    Success --> Cleanup["Remove Temporary Checkout"]
    Failure --> Cleanup
    Cleanup --> Start
```

## Detailed Processing Stages

### 1. Admission and Queueing

`add_job(job_id, job)` first assigns the supplied `JobStatus` to `job_status[job_id]`, then calls `processing_queue.put(job_id)`. Since the queue is bounded, this call can block when the configured capacity is full. The method does not persist the newly queued state immediately.

### 2. Cache Lookup

Processing begins by setting the status to `processing`, assigning `started_at`, recording the main model, and setting progress to `Starting repository clone...`. The worker then asks `CacheManager` for cached documentation.

A cache hit is accepted only when both conditions hold:

1. The cache entry is still within the cache expiration period.
2. The path returned by the cache exists on disk.

For a valid hit, the worker marks the job `completed`, sets `completed_at` and `docs_path`, changes progress to `Documentation retrieved from cache`, saves statuses, and returns without cloning or running the generator. The configured cache expiry is 365 days in `WebAppConfig`.

### 3. Repository Preparation

For a cache miss, `GitHubRepoProcessor.get_repo_info()` extracts the owner and repository name and supplies a clone URL. The checkout path is constructed as:

```text
<temporary directory>/<job ID>
```

The worker updates progress with the repository full name and calls `clone_repository()` with the optional `commit_id`. Without a commit, the processor uses a shallow clone with the configured depth. With a commit, it performs a full clone and checks out that commit.

A false return from cloning raises an exception and sends the job to the failed path.

### 4. Documentation Generation

After cloning, progress advances through repository analysis and documentation generation. The worker creates a job-specific output directory:

```text
<OUTPUT_BASE_DIR>/<DOCS_DIR>/<job ID>-docs
```

It then calls `Config.from_web_job()` with the temporary repository path and that output directory. Configuration remains environment-driven, including model and provider settings.

`DocumentationGenerator.run()` is asynchronous. Because `_process_job()` runs in a normal thread method, the worker creates a new event loop, installs it for the current thread, runs the generator to completion, and closes the loop in a `finally` block. The generator builds the dependency graph, prepares the module tree, generates leaf and parent documentation, and writes metadata and Markdown output.

### 5. Result Caching and Completion

After generation, the worker converts the configured documentation directory to an absolute path and registers it with `CacheManager`. It then records:

- `status = "completed"`
- `completed_at = datetime.now()`
- `docs_path = <absolute documentation path>`
- `progress = "Documentation generation completed"`

The complete in-memory job map is serialized to `jobs.json`.

### 6. Failure and Cleanup

Any exception raised during lookup, cloning, configuration, generation, caching, or persistence is caught by `_process_job()`. The job is marked `failed`, `completed_at` is set, `error_message` receives the exception text, and progress is prefixed with `Failed:`.

Temporary repository cleanup runs in the `finally` block after both success and failure. The implementation invokes `rm -rf` on the job checkout path. Cleanup errors are logged separately and do not replace the original job result.

## Persistence and Recovery

### Job Status File

`save_job_statuses()` creates the cache directory when necessary and writes every in-memory job to `jobs.json`. Datetimes are stored as ISO 8601 strings. `load_job_statuses()` reads the file during construction but restores only records whose status is `completed`; queued, processing, and failed records are intentionally not reloaded to avoid resuming inconsistent work.

This design means the status file is primarily a completed-job history, not a durable queue. A process restart does not resume in-flight work.

### Cache-Based Reconstruction

If `jobs.json` does not exist, the worker attempts backward-compatible reconstruction from `CacheManager.cache_index`. For each cache entry, it obtains repository information, derives a job ID by replacing `/` in the repository full name with `--`, and creates a completed `JobStatus` whose documentation path and creation time come from the cache entry. Reconstructed records use `Reconstructed from cache` as progress and are then persisted.

A repository whose metadata cannot be parsed is skipped and logged. Reconstruction does not run when a jobs file exists, even if that file contains no completed records.

## Lifecycle Management

### Starting

`start()` is idempotent while `running` is true. On the first call it sets the flag, starts a daemon thread targeting `_worker_loop()`, and logs that the worker started. Because the thread is daemonized, it does not keep the Python process alive during interpreter shutdown.

### Stopping

`stop()` only sets `running` to `False`. It does not interrupt a currently running clone or documentation generation call, remove queued IDs, join the thread, or persist a final state. The current job can therefore finish after `stop()` is called, while a queued job may remain in the queue until the process exits or the worker is started again.

## Public API

| Method | Behavior |
| --- | --- |
| `__init__(cache_manager, temp_dir=None)` | Initializes queue and state, then loads completed statuses or reconstructs them from cache. |
| `start()` | Starts the daemon worker thread if it is not already running. |
| `stop()` | Requests loop termination by clearing the running flag. |
| `add_job(job_id, job)` | Stores a job and blocks if the bounded queue is full before enqueueing its ID. |
| `get_job_status(job_id)` | Returns the matching `JobStatus`, or `None` when unknown. |
| `get_all_jobs()` | Returns the in-memory job-status dictionary. |
| `load_job_statuses()` | Loads completed records from disk or reconstructs them from cache when the file is absent. |
| `save_job_statuses()` | Serializes all current in-memory statuses to `jobs.json`. |

Methods beginning with an underscore are internal coordination methods and should not be treated as external integration points.

## Configuration and Filesystem Layout

The worker uses these defaults from `WebAppConfig`:

| Setting | Default | Use |
| --- | --- | --- |
| `CACHE_DIR` | `./output/cache` | Cache index and `jobs.json`. |
| `TEMP_DIR` | `./output/temp` | Temporary repository checkouts. |
| `QUEUE_SIZE` | `100` | Maximum number of queued job IDs. |
| `CACHE_EXPIRY_DAYS` | `365` | Cache validity period. |
| `CLONE_TIMEOUT` | `300` seconds | Default clone timeout enforced by the repository processor. |
| `CLONE_DEPTH` | `1` | Shallow clone depth when no commit is requested. |

Generated documentation is written below the configured output base and documentation directory, using a job-specific suffix to prevent separate jobs from sharing an output directory.

## Concurrency and Threading Considerations

The design has one explicit concurrency boundary: a producer can enqueue jobs while the daemon worker consumes them. The standard `Queue` protects queue operations, but `job_status` is a normal dictionary and `JobStatus` objects are mutated in place. Callers reading status concurrently should treat values as eventually consistent and should avoid mutating returned objects.

The documentation generator creates its own asynchronous event loop inside the worker thread. This keeps asynchronous generation isolated from the web server's event loop, but it also means the worker thread remains occupied for the entire generation request. `CODEWIKI_CONCURRENCY`, if used by the generator, controls work inside documentation generation rather than the number of `BackgroundWorker` threads.

## Error Handling and Observability

The worker logs errors at each major boundary:

- Worker-loop exceptions are logged and followed by a one-second delay.
- Cache loading and saving failures are logged by the collaborating cache or file utility.
- Repository clone failures include the processor's reported error.
- Job failures include the job ID and exception text.
- Temporary-directory cleanup failures are logged without hiding the job outcome.

Progress text is intended for UI polling and is not a machine-readable event stream. Consumers that need reliable state should inspect `status`, timestamps, `docs_path`, and `error_message` together.

## Operational Caveats

- **No retry mechanism:** `RETRY_COOLDOWN_MINUTES` exists in configuration, but this worker does not automatically retry failed jobs.
- **No queue durability:** queued IDs are held only in memory. A restart loses them.
- **Completed-only restoration:** failed and in-progress records are not restored from `jobs.json`.
- **Potential duplicate IDs:** adding an existing job ID overwrites its dictionary entry while an older queue entry may still exist.
- **Path safety depends on job IDs:** the job ID is used in a filesystem path and should be sanitized by the caller.
- **Cleanup is platform-specific:** the final cleanup uses the Unix `rm` command rather than a platform-neutral directory removal API.
- **Stop is cooperative:** stopping does not cancel an active clone or generation operation.

## End-to-End Interaction

```mermaid
sequenceDiagram
    participant Caller as Web Application
    participant Worker as Background Worker
    participant Cache as Cache Manager
    participant GitHub as GitHub Processor
    participant Generator as Documentation Generator
    participant Disk as Filesystem

    Caller->>Worker: add_job(job ID, JobStatus)
    Worker->>Worker: enqueue job ID
    Worker->>Worker: dequeue and mark processing
    Worker->>Cache: get_cached_docs(repository URL)
    alt cache hit
        Cache-->>Worker: existing documentation path
        Worker->>Disk: save completed status
        Worker-->>Caller: status available by job ID
    else cache miss
        Worker->>GitHub: get_repo_info(repository URL)
        GitHub-->>Worker: repository metadata
        Worker->>GitHub: clone_repository(clone URL, temp path, commit)
        GitHub-->>Worker: clone result
        Worker->>Generator: run with web-job configuration
        Generator-->>Worker: generated documentation
        Worker->>Cache: add_to_cache(repository URL, docs path)
        Worker->>Disk: save completed status
        Worker->>Disk: remove temporary checkout
        Worker-->>Caller: status and documentation path available
    end
```

## Summary

The Background Worker is the frontend orchestration point for asynchronous documentation jobs. Its key design choices are a bounded in-memory queue, a single daemon consumer, cache-first execution, isolated event-loop execution for the asynchronous generator, completed-job persistence, and unconditional temporary-checkout cleanup. The module improves request responsiveness and avoids repeated generation, while its non-durable queue and cooperative shutdown behavior should be considered when designing deployment, monitoring, and job-submission flows.
