# Frontend Github Processing

The Frontend Github Processing module provides the web application's repository-ingestion boundary for GitHub repositories. Its `GitHubRepoProcessor` utility validates repository URLs, extracts normalized repository metadata, and clones repositories into a local working directory. It also supports cloning either the latest shallow history or a specific commit when reproducible source retrieval is required.

The module is intentionally focused on Git operations and URL handling. Queueing, background execution, caching, job status, and documentation generation are handled by neighboring frontend and backend modules.

## Responsibilities

The Frontend Github Processing module is responsible for:

- Accepting GitHub repository URLs and checking their basic shape.
- Extracting an owner and repository name from a URL.
- Normalizing `.git` suffixes in repository names.
- Building a canonical repository name and HTTPS clone URL.
- Creating the parent directory for a clone target.
- Cloning with the configured shallow depth when no commit is requested.
- Performing a full clone and checking out a requested commit when a commit ID is supplied.
- Logging Git failures and removing partially prepared repositories when an operation cannot complete.

It does not authenticate with GitHub, inspect repository contents, analyze source dependencies, or generate documentation itself.

## Architecture Overview

`GitHubRepoProcessor` is a stateless utility class. All exposed operations are static methods, so callers do not need to create a processor instance or maintain processor-specific state.

```mermaid
flowchart LR
    WebRoutes["Web Routes"] --> Processor["GitHub Repo Processor"]
    Processor --> Validator["URL Validation"]
    Processor --> Metadata["Repository Metadata"]
    Processor --> Git["Git Subprocess"]
    Processor --> Config["Web App Config"]
    Git --> WorkingTree["Local Working Tree"]
    Processor --> Logs["Application Logs"]
```

The frontend route or background workflow supplies the repository URL, clone destination, and optional commit ID. The processor delegates timeout and shallow-clone settings to `WebAppConfig`, then invokes the local `git` executable through `subprocess.run`.

## Component Structure

### GitHub Repo Processor

The `GitHubRepoProcessor` class contains three operations:

| Operation | Purpose | Result |
| --- | --- | --- |
| `is_valid_github_url(url)` | Checks whether a URL targets `github.com` or `www.github.com` and contains at least an owner and repository path segment. | Boolean |
| `get_repo_info(url)` | Extracts the owner and repository, removes a trailing `.git`, and constructs canonical metadata. | Dictionary with `owner`, `repo`, `full_name`, and `clone_url` |
| `clone_repository(clone_url, target_dir, commit_id=None)` | Clones a repository using either shallow or full history and optionally checks out a commit. | Boolean success indicator |

The methods are independent at the API level. A caller may validate a URL before requesting metadata or cloning, although `get_repo_info` and `clone_repository` do not repeat URL validation themselves.

## Repository URL Handling

### Validation Rules

`is_valid_github_url` parses the input with `urlparse` and applies these checks:

1. The network location must be `github.com` or `www.github.com`, case-insensitively.
2. The path must contain at least two slash-separated segments after leading and trailing slashes are removed.
3. The first two segments, interpreted as owner and repository, must be non-empty.
4. Any parsing exception results in `False`.

The validation is deliberately structural rather than a complete GitHub API validation. For example, it does not verify that the repository exists, that the caller can access it, or that additional path segments are invalid.

```mermaid
flowchart TD
    Start["Receive URL"] --> Parse["Parse URL"]
    Parse --> Host{{"GitHub Host?"}}
    Host -->|"No"| Invalid["Return False"]
    Host -->|"Yes"| Segments["Split Repository Path"]
    Segments --> Shape{{"At Least Owner And Repository?"}}
    Shape -->|"No"| Invalid
    Shape -->|"Yes"| Names{{"First Two Segments Nonempty?"}}
    Names -->|"No"| Invalid
    Names -->|"Yes"| Valid["Return True"]
```

### Metadata Normalization

`get_repo_info` treats the first two path segments as the owner and repository. If the repository segment ends with `.git`, the suffix is removed before constructing the result. The returned clone URL always uses the HTTPS form:

```text
https://github.com/{owner}/{repo}.git
```

The method returns the following fields:

- `owner`: GitHub account or organization from the first path segment.
- `repo`: Repository name without a trailing `.git` suffix.
- `full_name`: The normalized `owner/repo` identifier.
- `clone_url`: The normalized HTTPS URL used by Git.

Because this method assumes the URL has at least two path segments, callers should validate untrusted input before calling it.

## Clone Workflow

`clone_repository` prepares the parent of `target_dir` with `os.makedirs(..., exist_ok=True)`, then selects one of two workflows based on whether `commit_id` is present.

### Latest Revision Workflow

When no commit ID is supplied, the processor runs a shallow clone using `WebAppConfig.CLONE_DEPTH`. The configured value is currently `1`, which minimizes history transfer while providing the repository's current revision.

```text
git clone --depth 1 {clone_url} {target_dir}
```

### Specific Commit Workflow

When a commit ID is supplied, the processor performs a full clone rather than a shallow clone. It then runs `git checkout {commit_id}` in the target directory. This ensures that the requested commit can be available locally even when it is not reachable from a shallow checkout.

```mermaid
flowchart TD
    Request["Clone Request"] --> Parent["Create Target Parent"]
    Parent --> Commit{{"Commit ID Provided?"}}
    Commit -->|"No"| Shallow["Clone With Configured Depth"]
    Shallow --> Success["Return True"]
    Commit -->|"Yes"| Full["Clone Full Repository"]
    Full --> CloneOk{{"Clone Succeeded?"}}
    CloneOk -->|"No"| CloneFailure["Log Error And Return False"]
    CloneOk -->|"Yes"| Checkout["Checkout Requested Commit"]
    Checkout --> CheckoutOk{{"Checkout Succeeded?"}}
    CheckoutOk -->|"Yes"| Success
    CheckoutOk -->|"No"| Cleanup["Remove Target Directory"]
    Cleanup --> CheckoutFailure["Log Error And Return False"]
```

### Process Interaction

The clone operation uses two subprocess calls for a commit-specific request and one for a normal request. Standard output and standard error are captured as text. A non-zero Git exit status is treated as failure, and the method returns `False` rather than raising the subprocess error to its caller.

```mermaid
sequenceDiagram
    participant Caller
    participant Processor as GitHub Repo Processor
    participant Config as Web App Config
    participant Git
    participant Filesystem

    Caller->>Processor: clone_repository(url, target, commit)
    Processor->>Filesystem: Create target parent directory
    alt No commit requested
        Processor->>Config: Read clone depth and timeout
        Processor->>Git: git clone --depth N
        Git-->>Processor: Exit status and diagnostics
    else Commit requested
        Processor->>Config: Read clone timeout
        Processor->>Git: git clone
        Git-->>Processor: Exit status and diagnostics
        alt Clone succeeds
            Processor->>Git: git checkout commit
            Git-->>Processor: Exit status and diagnostics
        else Clone fails
            Processor-->>Caller: False
        end
    end
    alt Operation succeeds
        Processor-->>Caller: True
    else Operation fails after directory creation
        Processor->>Filesystem: Remove partial target when applicable
        Processor-->>Caller: False
    end
```

## Configuration Dependency

The module reads Git-related settings from `WebAppConfig` in the frontend configuration module:

| Setting | Current value | Use |
| --- | --- | --- |
| `CLONE_TIMEOUT` | `300` seconds | Timeout for clone subprocesses. |
| `CLONE_DEPTH` | `1` | History depth for normal shallow clones. |

The commit checkout operation uses a separate fixed `30`-second timeout. Directory constants and directory initialization in `WebAppConfig` are not directly used by `GitHubRepoProcessor`; the caller provides the target path.

## Failure Handling

The processor uses a boolean contract for clone outcomes:

- `True` means the requested clone workflow completed successfully.
- `False` means URL parsing, cloning, checkout, or another operation failed.

Failures are logged with the module logger. Clone failures return immediately after logging the Git diagnostic. Checkout failures additionally remove the target directory when it exists. Unexpected exceptions are caught, logged, and followed by cleanup of the target directory when possible.

This cleanup behavior prevents a failed commit checkout or unexpected cloning error from leaving a directory that appears to be a valid repository to later processing stages.

## Data Flow Through the Frontend

The module typically participates in a larger frontend workflow in which a repository submission is accepted by the web layer, prepared locally, and then passed to analysis or documentation generation. The surrounding queue, cache, and job-status behavior belongs to the other modules named in the module tree and is not implemented here.

```mermaid
flowchart LR
    Submission["Repository Submission"] --> Route["Web Route"]
    Route --> Validation["GitHub URL Validation"]
    Validation --> Info["Repository Metadata"]
    Info --> Clone["Repository Clone"]
    Clone --> LocalRepo["Local Repository"]
    LocalRepo --> Analysis["Dependency Analysis"]
    Analysis --> Documentation["Documentation Generation"]
    Clone --> Failure["Logged Failure"]
```

The final two stages are consumers in the broader application flow, not responsibilities of `GitHubRepoProcessor`. The processor's output is the local working tree and a success flag.

## Operational Considerations

### Git Availability

The runtime environment must provide an executable named `git`. The processor does not install Git, authenticate credentials, or translate Git errors into specialized exception types.

### Remote Access

The clone URL is always generated as an HTTPS URL. Access to private repositories therefore depends on the runtime's Git credential configuration, credential helper, token setup, or other external authentication mechanism.

### Timeouts

Normal and full clone operations use `WebAppConfig.CLONE_TIMEOUT`. The commit checkout has a fixed 30-second timeout. A timeout is handled as an exception by the surrounding method and produces a `False` result after cleanup where applicable.

### Target Directory Safety

The caller controls `target_dir`. The processor creates its parent directory and may recursively remove `target_dir` after a failed checkout or unexpected exception. Callers should therefore provide an isolated temporary or job-specific path rather than a directory containing unrelated files.

### URL Scope

Validation accepts repository-shaped URLs on the two supported GitHub hosts. It does not perform a network check or enforce a particular number of path segments. Callers that require strict repository URLs should apply additional policy before cloning.

## Usage Contract

A safe caller flow is:

```python
if not GitHubRepoProcessor.is_valid_github_url(repository_url):
    return False

repository = GitHubRepoProcessor.get_repo_info(repository_url)
return GitHubRepoProcessor.clone_repository(
    repository["clone_url"],
    target_directory,
    commit_id,
)
```

The example illustrates the intended sequencing without requiring the processor to own request validation, job management, or downstream analysis.

## Testing Focus

Tests for the Frontend Github Processing module should cover:

- Accepted `github.com` and `www.github.com` hosts.
- Host matching that is case-insensitive.
- Missing owners or repository path segments.
- Repository URLs with and without a `.git` suffix.
- Canonical metadata and clone URL construction.
- Shallow clone command construction when no commit ID is supplied.
- Full clone followed by checkout when a commit ID is supplied.
- Non-zero clone and checkout exit statuses.
- Cleanup after checkout failure and unexpected exceptions.
- Timeout propagation through the boolean failure contract.
- Creation of the target directory's parent path.

Subprocesses should be mocked in unit tests so tests do not require network access or a live GitHub repository.

## Boundaries And Extension Points

The module can be extended without changing its central responsibilities by adding:

- More explicit URL policy, such as rejecting extra path segments or query parameters.
- Structured error results while preserving a compatibility wrapper for the boolean API.
- Authentication or credential injection supplied by the hosting environment.
- A configurable checkout timeout in `WebAppConfig`.
- Support for additional clone strategies when a repository revision is unavailable from the default remote.

Such changes should preserve the separation between repository retrieval and the analysis or documentation-generation stages that consume the resulting local checkout.
