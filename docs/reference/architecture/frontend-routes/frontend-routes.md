# Frontend Routes

The Frontend Routes module is the HTTP boundary for CodeWiki's web application. It renders the repository submission page, validates and queues documentation jobs, exposes job status, redirects users to completed documentation, and serves generated Markdown as HTML. The module coordinates the Frontend Background and Cache, Frontend GitHub Processing, Frontend Models, Frontend Configuration, Frontend Template Utils, and Shared Utils modules without owning their persistence, cloning, or documentation-generation implementations.

## Responsibilities

The `WebRoutes` class has five primary responsibilities:

- Render the submission page with recently created jobs.
- Accept and validate a GitHub repository URL and optional commit identifier.
- Prevent duplicate, rapidly repeated, or unnecessary processing through job-state and cache checks.
- Expose job status and documentation-viewing operations through typed FastAPI responses and redirects.
- Safely locate generated files, convert Markdown to HTML, and provide the documentation viewer with navigation and metadata.

`WebRoutes` receives a `BackgroundWorker` and a `CacheManager` through its constructor. This keeps request handling dependent on abstractions that already manage queue state and cached documentation.

## Architecture Overview

```mermaid
flowchart TD
    Browser["Browser"] --> Routes["WebRoutes"]
    Routes --> Worker["Background Worker"]
    Routes --> Cache["Cache Manager"]
    Routes --> GitHub["GitHub Repository Processor"]
    Routes --> Models["Frontend Models"]
    Routes --> Templates["Template Utilities and Templates"]
    Routes --> Files["Shared File Manager"]
    Worker --> Generator["Documentation Generator"]
    Worker --> Cache
    GitHub --> Repository["GitHub Repository"]
    Files --> Docs["Generated Documentation Files"]
    Templates --> Browser
```

The route layer is deliberately orchestration-oriented:

- The **Background Worker** owns the queue and the lifecycle of `JobStatus` records.
- The **Cache Manager** determines whether a normalized repository already has usable documentation.
- The **GitHub Repository Processor** validates repository URLs and extracts repository identity.
- The **Frontend Models** define the internal job record and the serialized status response.
- **Template Utilities and Templates** render the web page and documentation viewer.
- The **Shared File Manager** reads JSON metadata and Markdown content from disk.

## Route Handler Surface

The class methods are asynchronous handlers intended to be registered by the FastAPI application. The exact external route registration is outside this component, so the method names below are the authoritative interface visible in this module.

| Handler | Input | Result | Main failure responses |
| --- | --- | --- | --- |
| `index_get` | FastAPI `Request` | `HTMLResponse` containing the submission page | Rendering errors propagate to the application |
| `index_post` | FastAPI `Request`, required `repo_url` form field, optional `commit_id` form field | `HTMLResponse` containing validation, queue, cache, or error feedback | User-facing validation feedback is rendered in the page |
| `get_job_status` | `job_id` | `JobStatusResponse` | `404` when the job does not exist |
| `view_docs` | `job_id` | `302` redirect to the static documentation viewer | `404` for missing, incomplete, or unavailable documentation |
| `serve_generated_docs` | `job_id`, optional `filename` defaulting to `overview.md` | `HTMLResponse` containing rendered documentation | `400` for invalid identifiers or paths, `404` for missing jobs/files, `500` for read or rendering errors |

The redirect target used by `view_docs` is `/static-docs/{job_id}/`. This is the only concrete public path assembled by `WebRoutes`; the application wiring determines how the handler itself is mounted.

## Request Lifecycle

### Render the Submission Page

`index_get` obtains all known jobs from the background worker, sorts them by `created_at` in descending order, and passes the most recent 100 records to `WEB_INTERFACE_TEMPLATE`. The initial context contains empty repository and commit fields and no message.

```mermaid
flowchart TD
    Request["GET request"] --> GetJobs["Read all jobs"]
    GetJobs --> Sort["Sort by creation time"]
    Sort --> Limit["Keep newest 100 jobs"]
    Limit --> Context["Build empty form context"]
    Context --> Render["Render web interface template"]
    Render --> Response["Return HTML response"]
```

The implementation comment says “last 10,” but the active slice is `[:100]`; the behavior is therefore a maximum of 100 recent jobs.

### Submit a Repository

`index_post` first invokes `cleanup_old_jobs`, strips whitespace from both form values, and then follows a validation and deduplication pipeline.

```mermaid
flowchart TD
    Submit["Submit repository form"] --> Cleanup["Remove old completed and failed jobs"]
    Cleanup --> NormalizeInput["Strip repository and commit values"]
    NormalizeInput --> HasUrl{{"Repository URL present?"}}
    HasUrl -->|"No"| InvalidMessage["Render missing URL error"]
    HasUrl -->|"Yes"| ValidUrl{{"Valid GitHub URL?"}}
    ValidUrl -->|"No"| InvalidMessage
    ValidUrl -->|"Yes"| NormalizeUrl["Normalize repository URL"]
    NormalizeUrl --> JobId["Derive job identifier"]
    JobId --> Existing["Look up existing job"]
    Existing --> Cooldown["Apply processing and retry rules"]
    Cooldown --> ExistingDecision{{"Reusable job?"}}
    ExistingDecision -->|"No"| ExistingMessage["Render duplicate or retry-cooldown error"]
    ExistingDecision -->|"Yes"| Cache["Look up cached documentation"]
    Cache --> CachedDecision{{"Valid cached files exist?"}}
    CachedDecision -->|"Yes"| CachedJob["Create completed cache-backed job"]
    CachedDecision -->|"No"| Queue["Create and enqueue queued job"]
    Queue --> QueueMessage["Render queue success message"]
    CachedJob --> CacheMessage["Render cache success message"]
    InvalidMessage --> Response["Render web interface HTML"]
    ExistingMessage --> Response
    QueueMessage --> Response
    CacheMessage --> Response
```

#### Input Validation and Normalization

1. A missing repository URL produces `Please enter a GitHub repository URL`.
2. `GitHubRepoProcessor.is_valid_github_url` requires a `github.com` or `www.github.com` host and at least two non-empty path segments.
3. `_normalize_github_url` asks `GitHubRepoProcessor.get_repo_info` for the canonical owner and repository name, then produces `https://github.com/{full_name}`. If extraction fails, it falls back to removing a trailing slash and lowercasing the input.
4. The optional commit identifier is stripped but otherwise passed through unchanged. The worker and GitHub processor decide how that identifier is checked out.

#### Job Identity and Duplicate Handling

`_repo_full_name_to_job_id` converts an owner/repository name into an identifier by replacing `/` with `--`. For example, an owner and repository pair becomes `owner--repository`. This identifier is used for job lookup and for the generated documentation directory conventions established by the worker.

An existing job is treated as follows:

- `queued` and `processing` jobs remain active and produce an “already being processed” error.
- A `failed` job created within `WebAppConfig.RETRY_COOLDOWN_MINUTES` produces a retry-cooldown error.
- Older failed jobs and other old or completed records are discarded from the duplicate decision, allowing reuse of the identifier.

#### Cache Short-Circuit

When `CacheManager.get_cached_docs` returns a path and that path exists, the route does not enqueue work. Instead, it creates a completed `JobStatus` with progress `Retrieved from cache` and stores it directly in the worker's in-memory status map. The response tells the user that documentation was found in the cache.

The cache manager itself applies the configured expiry policy and updates cache access time. The route additionally checks the returned path with `Path.exists()` so a stale index entry cannot be treated as immediately viewable documentation.

#### Queue Submission

When there is no active job and no usable cache entry, `index_post` creates a queued `JobStatus` containing the normalized URL and optional commit identifier, then calls `BackgroundWorker.add_job`. Queue failures are caught and returned as an error message with the exception and formatted traceback. On successful submission, the repository field is cleared before the form is rendered again.

The response always re-reads and sorts all jobs before rendering. Unlike `index_get`, this path does not slice the list, so a submission response may include more than 100 jobs.

## Job Status API

`get_job_status` delegates lookup to `BackgroundWorker.get_job_status`. A missing record raises an HTTP 404 with `Job not found`. A found `JobStatus` is converted with `asdict` and used to construct `JobStatusResponse`.

The response model exposes the job lifecycle and output information:

- Identity: `job_id` and `repo_url`.
- State: `status`, `progress`, and optional `error_message`.
- Timing: `created_at`, `started_at`, and `completed_at`.
- Output: optional `docs_path`.
- Generation context: optional `main_model` and `commit_id`.

The route does not poll, mutate, or infer status. State transitions are owned by the background worker.

## Documentation Viewing

### Redirect to the Viewer

`view_docs` verifies that a job exists, has status `completed`, has a documentation path, and points to an existing path. Only then does it return a temporary redirect to `/static-docs/{job_id}/`.

This method does not read or render a file. It separates the decision that documentation is available from the file-serving and Markdown conversion performed by `serve_generated_docs`.

### Resolve a Documentation File

`serve_generated_docs` accepts a safe job identifier and a filename. Its resolution flow supports both active job records and cache recovery.

```mermaid
flowchart TD
    Request["Request documentation file"] --> ValidateId["Validate job identifier"]
    ValidateId -->|"Invalid"| BadRequest["Return 400"]
    ValidateId -->|"Valid"| Lookup["Look up job status"]
    Lookup --> JobFound{{"Job exists?"}}
    JobFound -->|"Yes"| Completed{{"Completed with docs path?"}}
    Completed -->|"No"| NotAvailable["Return 404 documentation unavailable"]
    Completed -->|"Yes"| UseJobPath["Use job documentation path"]
    JobFound -->|"No"| Decode["Convert job ID to repository name"]
    Decode --> CacheLookup["Look up cache using repository URL"]
    CacheLookup --> CacheFound{{"Cached files exist?"}}
    CacheFound -->|"No"| NotFound["Return 404 documentation not found"]
    CacheFound -->|"Yes"| Recreate["Recreate completed job status"]
    Recreate --> Persist["Persist reconstructed job statuses"]
    Persist --> UseCachePath["Use cached documentation path"]
    UseJobPath --> LoadSupport["Load module tree and metadata"]
    UseCachePath --> LoadSupport
    LoadSupport --> ResolveFile["Resolve requested file beneath docs root"]
    ResolveFile --> Exists{{"File exists?"}}
    Exists -->|"No"| FileMissing["Return 404 file not found"]
    Exists -->|"Yes"| Read["Read Markdown text"]
    Read --> Convert["Convert Markdown to HTML"]
    Convert --> Render["Render documentation viewer template"]
    Render --> Response["Return HTML response"]
```

#### Job-Backed Resolution

For a known job, the method requires `completed` status and a non-empty `docs_path`. It uses the job's repository URL to populate the viewer context.

#### Cache-Backed Recovery

For an unknown job, `_job_id_to_repo_full_name` reverses `--` into `/`, constructs a GitHub repository URL, and queries the cache. If a valid cached path exists, the method reconstructs a completed `JobStatus`, stores it in `background_worker.job_status`, and calls `save_job_statuses`. Cache recovery therefore makes a previously untracked cached result visible to later status and viewing operations.

The reverse conversion is intentionally limited by the upstream job-ID convention. It assumes the separator `--` represents the owner/repository boundary and does not carry commit information.

#### Supporting Files and Viewer Context

After locating the documentation directory, the method optionally loads:

- `module_tree.json`, used as `navigation`.
- `metadata.json`, used as `metadata`.

Failure to parse either optional file is ignored, leaving the corresponding context value as `None`. The requested file defaults to `overview.md`. Markdown is read through `FileManager.load_text`, converted by `markdown_to_html`, titled through `get_file_title`, and rendered through `DOCS_VIEW_TEMPLATE`.

The viewer receives `repo_name`, `title`, converted `content`, `navigation`, `current_page`, `job_id`, and `metadata`. The repository name is derived from the final segment of the repository URL.

## Path and Identifier Safety

The route applies several protections before reading generated documentation:

- `job_id` must match `^[A-Za-z0-9_.-]+$`; slashes, spaces, and other characters are rejected with HTTP 400.
- The requested file is resolved with `Path.resolve()`.
- The resolved file must equal the resolved documentation root or have the documentation root as an ancestor. A path escaping the documentation directory is rejected with HTTP 400.
- The file must exist before it is read; missing files produce HTTP 404.

The filename is not restricted to a single path segment. This permits nested documentation files while the resolved-path check prevents traversal outside the selected documentation root.

## Cleanup and Retention

`cleanup_old_jobs` removes in-memory job status entries whose creation time is older than `WebAppConfig.JOB_CLEANUP_HOURS` and whose status is `completed` or `failed`. Queued and processing jobs are retained regardless of age, preventing the route layer from removing active work.

With the current configuration, cleanup uses:

- `JOB_CLEANUP_HOURS = 24000` hours.
- `RETRY_COOLDOWN_MINUTES = 3` minutes.
- Cache expiry controlled separately by `CACHE_EXPIRY_DAYS = 365`.

Cleanup is called when a repository is submitted, while the GET handler leaves its cleanup call disabled. The route layer removes status entries only; cache-file lifecycle remains the responsibility of the cache subsystem.

## Error Semantics

The module uses two complementary error strategies:

- **Rendered form feedback:** Missing or invalid repository input, duplicate submissions, retry cooldowns, queue failures, and cache hits are represented in the web interface context through `message` and `message_type`.
- **HTTP exceptions:** Missing jobs, unavailable documentation, invalid job identifiers, invalid paths, missing files, and rendering failures are returned as FastAPI `HTTPException` instances with 400, 404, or 500 status codes.

Unexpected file-serving failures include the filename, exception text, and formatted traceback in the 500 detail. This is useful for diagnosing server-side failures, but deployments should consider how exception details are exposed to clients.

## Integration Boundaries

### Frontend Background and Cache

The route layer depends on the background worker for job storage, queue insertion, status lookup, and durable status persistence. It depends on the cache manager for normalized repository documentation lookup. It does not perform documentation generation itself.

### Frontend GitHub Processing

The GitHub processor supplies URL validation and repository identity extraction. The route layer uses the extracted `full_name` as the stable basis for normalization and job IDs. Cloning and commit checkout occur downstream in background processing.

### Frontend Models

`JobStatus` is used for newly queued jobs and synthetic completed jobs created from cache hits. `JobStatusResponse` is the API serialization boundary for status requests. Both share the same field vocabulary, allowing `asdict` output from the dataclass-like job model to populate the response model.

### Frontend Template Utils

`render_template` is used for both the submission interface and the documentation viewer. The route layer supplies a context dictionary but does not own template parsing or presentation logic.

### Shared Utils

`FileManager` provides JSON and text reads for module metadata, navigation, and Markdown content. This centralizes file I/O and keeps route handlers focused on request orchestration.

## Operational Considerations

- The queue size is configured by `WebAppConfig.QUEUE_SIZE`; the default is 100. A full queue can cause `add_job` to raise, which is converted into rendered error feedback.
- Repository normalization must happen before cache lookup. Using an unnormalized URL would create a different cache hash for equivalent GitHub URLs.
- A completed job can become unavailable if its `docs_path` is removed, because both viewing methods verify filesystem existence.
- Cache recovery reconstructs status without commit information, so cache-backed jobs may expose `commit_id` as `None`.
- `index_get` limits displayed recent jobs to 100, while `index_post` currently displays the full status collection. This difference may matter as the job-status file grows.
- The route module assumes the viewer helpers and templates are available at runtime. Import or rendering failures are surfaced from the relevant handler rather than silently replaced.

## End-to-End Interaction

```mermaid
sequenceDiagram
    participant Browser
    participant Routes as WebRoutes
    participant Worker as BackgroundWorker
    participant Cache as CacheManager
    participant GitHub as GitHubRepoProcessor
    participant Generator as DocumentationGenerator

    Browser->>Routes: Submit repository URL and optional commit
    Routes->>GitHub: Validate and extract repository identity
    GitHub-->>Routes: Normalized repository information
    Routes->>Worker: Check existing job
    Routes->>Cache: Check cached documentation
    alt Cached documentation exists
        Cache-->>Routes: Documentation path
        Routes->>Worker: Record completed cache-backed job
        Routes-->>Browser: Render cache success
    else No usable cache
        Routes->>Worker: Add queued job
        Worker->>Generator: Process repository asynchronously
        Generator-->>Worker: Generated documentation path
        Worker->>Cache: Store documentation path
        Routes-->>Browser: Render queue success
    end
    Browser->>Routes: Request job status or documentation
    Routes->>Worker: Read job state
    Worker-->>Routes: Job status and documentation path
    Routes-->>Browser: JSON status or rendered documentation
```

## Summary

Frontend Routes is the coordination point between FastAPI requests and CodeWiki's asynchronous documentation pipeline. It standardizes repository identity, protects the queue from duplicate work, reuses valid cached output, exposes job lifecycle state, and turns generated Markdown plus navigation metadata into viewer responses. Its most important invariants are that only completed jobs with existing documentation are viewable, only safe job identifiers and in-root paths are served, and all repository submissions are normalized before job and cache decisions are made.
