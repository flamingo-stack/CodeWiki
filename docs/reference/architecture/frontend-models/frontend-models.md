# Frontend Models

The Frontend Models module defines the data contracts used by the CodeWiki web application when accepting repository submissions, tracking documentation-generation jobs, returning job status, and storing generated documentation in the cache. It is implemented in [`codewiki/src/fe/models.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/fe/models.py).

The module is intentionally small and framework-oriented:

- `RepositorySubmission` validates incoming repository-submission data.
- `JobStatus` is the mutable in-process representation of a documentation job.
- `JobStatusResponse` is the serialized API-facing representation of that job.
- `CacheEntry` describes a cached documentation result and its access metadata.

## Responsibilities

The Frontend Models module provides a shared vocabulary between the frontend routes, background processing, cache management, and clients consuming the web API. It does not start jobs, clone repositories, generate documentation, or persist records itself. Those behaviors belong to the surrounding frontend services.

Its responsibilities are to:

1. Validate that a submitted repository address is an HTTP URL.
2. Represent the lifecycle and outcome of a documentation-generation job.
3. Preserve optional timestamps and result metadata while work is in progress or after it finishes.
4. Describe cached documentation sufficiently for cache lookup and eviction logic.
5. Establish stable field names for API responses and internal coordination.

## Architecture Overview

The module sits between request handling, asynchronous work, and result delivery. The routes can construct a `RepositorySubmission` from incoming data and expose a `JobStatusResponse` to clients. Background processing updates a `JobStatus`, while cache management stores or retrieves a `CacheEntry` for completed documentation.

```mermaid
flowchart LR
    Client["Web Client"] --> Routes["Frontend Routes"]
    Routes --> Submission["RepositorySubmission"]
    Routes --> StatusResponse["JobStatusResponse"]
    Routes --> Job["JobStatus"]
    Background["Background Worker"] --> Job
    CacheManager["Cache Manager"] --> CacheEntry["CacheEntry"]
    Job --> StatusResponse
    Job --> CacheEntry
    StatusResponse --> Client
```

The relationships shown above are conceptual contracts. The model definitions themselves contain no service calls or persistence operations.

## Model Inventory

| Model | Kind | Primary Use | Validation or Behavior |
| --- | --- | --- | --- |
| `RepositorySubmission` | Pydantic model | Incoming repository submission | Requires `repo_url` and validates it as `HttpUrl` |
| `JobStatus` | Dataclass | Internal job state | Mutable container with optional lifecycle and result fields |
| `JobStatusResponse` | Pydantic model | Job-status API response | Validates and serializes response fields |
| `CacheEntry` | Dataclass | Cached documentation metadata | Mutable container for cache identity, location, and timestamps |

## Repository Submission

`RepositorySubmission` is a Pydantic `BaseModel` with one field:

| Field | Type | Required | Meaning |
| --- | --- | --- | --- |
| `repo_url` | `HttpUrl` | Yes | The repository address submitted for documentation generation |

Pydantic validates the value when the model is constructed. Invalid or non-HTTP URL input should be rejected before the request reaches job creation. The model does not include repository provider-specific fields, authentication data, branch selection, or generation options.

```python
submission = RepositorySubmission(repo_url="https://github.com/example/project")
repository_url = str(submission.repo_url)
```

The use of `HttpUrl` makes this model stricter than the string-based `repo_url` field used by the job models. Converting the value to `str` at an integration boundary gives downstream code a consistent string representation.

## Job Status

`JobStatus` is a dataclass representing the mutable internal state of one documentation-generation job.

### Fields

| Field | Type | Default | Meaning |
| --- | --- | --- | --- |
| `job_id` | `str` | Required | Identifier used to correlate requests, worker activity, and status responses |
| `repo_url` | `str` | Required | Repository being processed |
| `status` | `str` | Required | Lifecycle state, documented in code as `queued`, `processing`, `completed`, or `failed` |
| `created_at` | `datetime` | Required | Time at which the job was created |
| `started_at` | `Optional[datetime]` | `None` | Time at which processing began |
| `completed_at` | `Optional[datetime]` | `None` | Time at which processing ended |
| `error_message` | `Optional[str]` | `None` | Failure detail when processing does not complete successfully |
| `progress` | `str` | `""` | Human-readable progress information |
| `docs_path` | `Optional[str]` | `None` | Location of generated documentation after completion |
| `main_model` | `Optional[str]` | `None` | Model identifier associated with generation |
| `commit_id` | `Optional[str]` | `None` | Source revision used for the generated documentation |

The class does not enforce lifecycle transitions. Any service updating a `JobStatus` is responsible for setting timestamps and preserving sensible state progression. Likewise, `status` is a plain string rather than an enum, so callers should use the documented values consistently.

### Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Queued
    Queued --> Processing
    Processing --> Completed
    Processing --> Failed
    Completed --> [*]
    Failed --> [*]
```

A typical lifecycle uses the fields as follows:

1. Create a job with `job_id`, `repo_url`, `status="queued"`, and `created_at`.
2. When a worker claims the job, set `status="processing"` and populate `started_at`.
3. On success, set `status="completed"`, populate `completed_at`, and record `docs_path`, `main_model`, and `commit_id` as available.
4. On failure, set `status="failed"`, populate `completed_at`, and provide `error_message`.
5. Update `progress` throughout processing without changing the model shape.

## Job Status Response

`JobStatusResponse` mirrors the fields of `JobStatus` as a Pydantic model intended for API responses. This separation lets the application keep an internal mutable dataclass while validating the object that crosses the API boundary.

The response contains the same required fields and defaults as `JobStatus`:

- Required: `job_id`, `repo_url`, `status`, and `created_at`.
- Optional timestamps: `started_at` and `completed_at`.
- Optional outcome information: `error_message`, `docs_path`, `main_model`, and `commit_id`.
- Progress: `progress`, defaulting to an empty string.

The response model does not transform lifecycle state, calculate percentages, or infer missing timestamps. It exposes the state supplied by the route or service layer.

### Internal-to-API Flow

```mermaid
sequenceDiagram
    participant Client as Web Client
    participant Routes as Frontend Routes
    participant Worker as Background Worker
    participant Job as Job Status
    Client->>Routes: Submit repository URL
    Routes->>Job: Create queued job
    Routes-->>Client: Return job identifier
    Worker->>Job: Set processing state and start time
    Client->>Routes: Request job status
    Routes->>Job: Read current state
    Routes-->>Client: Build JobStatusResponse
    Worker->>Job: Record completion or failure
    Client->>Routes: Request final status
    Routes-->>Client: Return result metadata
```

## Cache Entry

`CacheEntry` is a dataclass for metadata about a cached documentation result.

| Field | Type | Meaning |
| --- | --- | --- |
| `repo_url` | `str` | Repository represented by the cached result |
| `repo_url_hash` | `str` | Stable cache key or lookup hash derived from the repository URL |
| `docs_path` | `str` | Location of the cached documentation |
| `created_at` | `datetime` | Time the cache entry was created |
| `last_accessed` | `datetime` | Most recent access time used by cache-management logic |

`CacheEntry` has no expiration policy, cache size policy, or filesystem behavior. The Cache Manager is responsible for interpreting `created_at` and `last_accessed`, deciding whether an entry is valid, and updating or removing it.

```mermaid
flowchart TD
    Request["Repository Request"] --> Hash["Calculate Repository URL Hash"]
    Hash --> Lookup["Look Up Cache Entry"]
    Lookup --> Decision{{"Cached Documentation Available?"}}
    Decision -->|"Yes"| Access["Update Last Accessed"]
    Access --> Docs["Serve Documentation"]
    Decision -->|"No"| Generate["Generate Documentation"]
    Generate --> Store["Create CacheEntry"]
    Store --> Docs
```

## Cross-Module Integration

The models are consumed by the surrounding frontend modules in these roles:

- **Frontend Routes** accepts repository submissions and exposes job status using the Pydantic models.
- **Frontend Background and Cache** updates `JobStatus` during asynchronous generation and uses `CacheEntry` when storing or retrieving documentation.
- **Frontend GitHub Processing** supplies repository and commit information that can be recorded in job metadata.
- **Frontend Config** supplies application behavior around the models, but configuration is not embedded in them.
- **CLI Models** and backend orchestration have separate model types for their own workflows; the frontend models should not be assumed to be interchangeable with those types.

These integrations are dependency relationships rather than inheritance relationships. None of the four classes calls another class in this module.

## Data Contract Considerations

### URL Representation

The submission boundary uses `HttpUrl`, while job state and API responses use `str`. Keep the validated submission value when creating a job, and normalize it at the boundary so URL formatting differences do not produce accidental inconsistencies in job or cache keys.

### Timestamps

All timestamp fields use `datetime`. The module does not declare timezone requirements. Producers should use a consistent timezone convention, preferably timezone-aware UTC values, so job duration and cache-age calculations remain reliable.

### Progress

`progress` is free-form text, not a numeric percentage or structured event list. Consumers should treat it as display text and avoid parsing it as a machine-readable protocol.

### Status Values

The documented status values are strings: `queued`, `processing`, `completed`, and `failed`. Because no enum or validator restricts them, lifecycle owners should centralize status updates and test for unexpected values at service boundaries.

### Optional Results

`docs_path`, `main_model`, and `commit_id` are optional because they may not be available when a job is queued, processing, or failed. Clients should not require these fields until the job reaches a successful terminal state.

## Example End-to-End Data

The following example shows the conceptual progression from request validation to a completed API response.

```python
from datetime import datetime, timezone

submission = RepositorySubmission(
    repo_url="https://github.com/example/project"
)

job = JobStatus(
    job_id="job-123",
    repo_url=str(submission.repo_url),
    status="queued",
    created_at=datetime.now(timezone.utc),
)

job.status = "completed"
job.completed_at = datetime.now(timezone.utc)
job.docs_path = "docs/project"
job.main_model = "documentation-model"
job.commit_id = "abc123"

response = JobStatusResponse(
    job_id=job.job_id,
    repo_url=job.repo_url,
    status=job.status,
    created_at=job.created_at,
    started_at=job.started_at,
    completed_at=job.completed_at,
    error_message=job.error_message,
    progress=job.progress,
    docs_path=job.docs_path,
    main_model=job.main_model,
    commit_id=job.commit_id,
)
```

## Maintenance Guidance

When extending the module:

1. Update both `JobStatus` and `JobStatusResponse` when adding job fields intended for API visibility.
2. Preserve compatible defaults for fields that are unavailable during early job states.
3. Add validation to the Pydantic models for externally supplied values, rather than relying on route-level checks alone.
4. Keep cache policy in the Cache Manager and job execution policy in the Background Worker.
5. If status values become a formal contract, replace the free-form string with a shared enum only after updating all producers and consumers.
6. Keep serialization behavior covered by tests at the route boundary, especially for optional datetimes and failure responses.

## Summary

Frontend Models is the contract layer for CodeWiki's web application. `RepositorySubmission` protects the repository-input boundary, `JobStatus` tracks mutable work, `JobStatusResponse` exposes validated status data, and `CacheEntry` identifies cached documentation. The module remains deliberately free of orchestration and storage logic, allowing the frontend routes, background worker, GitHub processor, and cache manager to evolve around stable data structures.
