# Cache Manager

The Cache Manager module provides persistent, repository-keyed caching for generated documentation. It keeps a JSON index on disk, maps each repository URL to a documentation path, applies a configurable age-based expiration policy, and records access timestamps for cache entries.

The implementation is centered on `CacheManager` in [`codewiki/src/fe/cache_manager.py`](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/fe/cache_manager.py). It collaborates with the frontend models and configuration modules for cache-entry structure and defaults, and with the shared file-manager utility for JSON persistence.

## Purpose and Responsibilities

The Cache Manager is responsible for:

- Creating the configured cache directory when it is initialized.
- Loading previously persisted cache metadata from `cache_index.json`.
- Converting repository URLs into stable, short SHA-256 keys.
- Returning an unexpired documentation path for a repository.
- Updating the last-accessed timestamp whenever a cached result is read.
- Adding and replacing repository cache entries.
- Removing individual entries from the index.
- Removing expired entries from the index in bulk.
- Recovering from a corrupted index by renaming it and starting with an empty in-memory index.

It manages cache metadata rather than the documentation artifacts themselves. In particular, removing or expiring an entry deletes it from the index but does not delete the file or directory identified by `docs_path`.

## Architecture Overview

```mermaid
flowchart LR
    Caller["Documentation Generation Caller"] --> Manager["Cache Manager"]
    Manager --> Hash["SHA-256 Repository Key"]
    Manager --> Index["In-Memory Cache Index"]
    Manager --> Json["cache_index.json"]
    Manager --> Docs["Generated Documentation Path"]
    Manager --> Config["WebAppConfig Defaults"]
    Manager --> Entry["CacheEntry Model"]
    Json --> FileManager["Shared File Manager"]
    FileManager --> Json
```

The Cache Manager owns the lifecycle of the index in memory. The shared file-manager utility performs JSON reads and writes, while `WebAppConfig` supplies default values and `CacheEntry` describes each indexed record.

## Core Component

### Cache Manager

`CacheManager` is instantiated with two optional settings:

- `cache_dir`: directory containing the cache index. If omitted or otherwise falsey, it uses `WebAppConfig.CACHE_DIR`, whose default is `./output/cache`.
- `cache_expiry_days`: maximum age of an entry, measured from `created_at`. If omitted or falsey, it uses `WebAppConfig.CACHE_EXPIRY_DAYS`, whose default is 365 days.

Initialization creates the cache directory, initializes an empty dictionary, and immediately attempts to load the persisted index.

```python
manager = CacheManager(
    cache_dir="./output/cache",
    cache_expiry_days=365,
)
```

The implementation uses local, naive `datetime` values from `datetime.now()`. Callers should therefore use a consistent system clock and timezone when sharing or moving cache directories.

## Cache Data Model

Each index entry is represented by `CacheEntry` and contains:

| Field | Type | Description |
| --- | --- | --- |
| `repo_url` | `str` | The exact repository URL used when the entry was created. |
| `repo_url_hash` | `str` | The first 16 hexadecimal characters of the URL's SHA-256 digest. |
| `docs_path` | `str` | Location of the generated documentation associated with the repository. |
| `created_at` | `datetime` | Timestamp used to determine expiration. |
| `last_accessed` | `datetime` | Timestamp updated when a valid entry is retrieved. |

The serialized index is a JSON object keyed by the repository hash. Timestamps are stored as ISO 8601 strings and reconstructed with `datetime.fromisoformat()`.

```json
{
  "0123456789abcdef": {
    "repo_url": "https://git.example.invalid/project",
    "repo_url_hash": "0123456789abcdef",
    "docs_path": "./output/docs/project",
    "created_at": "2026-01-15T12:00:00",
    "last_accessed": "2026-01-20T09:30:00"
  }
}
```

The hash key and the `repo_url_hash` field are intentionally redundant. The key enables lookup, while the field preserves the derived identity in the serialized record.

## Repository Keying

`get_repo_hash()` applies SHA-256 directly to the repository URL and truncates the hexadecimal digest to 16 characters. The URL is not normalized before hashing. Consequently, differences such as a trailing slash, casing, or alternate URL form produce different cache keys.

```mermaid
flowchart TD
    Url["Repository URL"] --> Encode["UTF-8 Encoding"]
    Encode --> Digest["SHA-256 Digest"]
    Digest --> Truncate["First 16 Hex Characters"]
    Truncate --> Key["Cache Index Key"]
```

The shortened key is intended to provide a compact filesystem- and JSON-friendly identifier. The cache does not perform a secondary URL comparison during lookup; the hash is the lookup identity.

## Read Path

`get_cached_docs(repo_url)` follows this sequence:

1. Derive the repository hash.
2. Look for that hash in the in-memory index.
3. If no entry exists, return `None`.
4. Compare the current time with `created_at`.
5. If the entry is younger than `cache_expiry_days`, update `last_accessed`, persist the index, and return `docs_path`.
6. If the entry is expired, remove it from the index and return `None`.

The method does not verify that `docs_path` currently exists, is readable, or still contains valid documentation. A successful cache lookup therefore means that the metadata is present and within its age window, not that the referenced artifact has been validated.

```mermaid
flowchart TD
    Start["Request Cached Documentation"] --> Hash["Compute Repository Hash"]
    Hash --> Found{"Entry Exists?"}
    Found -->|"No"| Miss["Return None"]
    Found -->|"Yes"| Age{"Entry Within Expiry?"}
    Age -->|"Yes"| Touch["Update last_accessed"]
    Touch --> Save["Persist Index"]
    Save --> Hit["Return docs_path"]
    Age -->|"No"| Remove["Remove Expired Entry"]
    Remove --> Miss
```

## Write and Removal Paths

### Adding an Entry

`add_to_cache(repo_url, docs_path)` computes the repository hash, creates a new `CacheEntry` using one current timestamp for both `created_at` and `last_accessed`, assigns it into `cache_index`, and saves the complete index. Adding an existing repository replaces its previous entry and resets its creation age.

The method does not create, copy, or validate `docs_path`. Documentation generation is expected to produce the artifact before registering its path.

### Removing an Entry

`remove_from_cache(repo_url)` computes the hash and, if present, deletes only the corresponding dictionary entry before saving the index. It is a no-op for an unknown repository and does not remove the associated documentation path from storage.

### Cleaning Expired Entries

`cleanup_expired_cache()` computes one cutoff timestamp and collects every entry whose `created_at` is earlier than that cutoff. It then removes those entries and saves the index once if at least one entry was removed. This avoids mutating the dictionary while iterating over it and reduces writes during bulk cleanup.

`last_accessed` is not considered during expiration. A frequently accessed entry still expires when its creation timestamp exceeds the configured age.

```mermaid
flowchart LR
    Trigger["Cleanup Trigger"] --> Cutoff["Current Time Minus Expiry"]
    Cutoff --> Scan["Scan Cache Index"]
    Scan --> Collect["Collect Old Repository Hashes"]
    Collect --> Delete["Delete Matching Index Entries"]
    Delete --> Changed{"Entries Removed?"}
    Changed -->|"Yes"| Persist["Save Index"]
    Changed -->|"No"| Done["Finish"]
    Persist --> Done
```

## Persistence and Recovery

The index file is always located at `cache_dir / "cache_index.json"`.

### Loading

During initialization, `load_cache_index()`:

- Skips loading when the file does not exist.
- Reads JSON through the shared file-manager utility when the file exists.
- Rebuilds `CacheEntry` objects from every serialized record.
- Parses `created_at` and `last_accessed` using ISO-format datetime parsing.

Any exception during reading, parsing, or entry reconstruction is treated as index corruption. The implementation logs an error, attempts to rename the index to `cache_index.json.corrupted.<unix_timestamp>`, and resets the in-memory index to an empty dictionary. If the backup rename also fails, that failure is logged separately.

This recovery behavior protects normal operation from a malformed index, but it can make all previously indexed documentation appear uncached until entries are added again.

### Saving

`save_cache_index()` serializes every in-memory entry and delegates the write to the shared file-manager utility. Serialization failures and write failures are logged and are not re-raised. A caller can therefore complete without an exception even when the persisted index is stale or unavailable; operational logs are needed to detect that condition.

## Component Interactions

```mermaid
sequenceDiagram
    participant Caller as Documentation Caller
    participant Manager as Cache Manager
    participant Config as WebAppConfig
    participant Model as CacheEntry Model
    participant Files as Shared File Manager
    participant Disk as Cache Index File

    Caller->>Manager: Construct manager
    Manager->>Config: Read cache defaults when needed
    Manager->>Disk: Check cache_index.json
    Manager->>Files: Load JSON
    Files-->>Manager: Serialized entries
    Manager->>Model: Rebuild CacheEntry objects
    Caller->>Manager: Get cached docs for repository URL
    Manager->>Manager: Hash URL and check age
    Manager->>Files: Save updated last_accessed
    Files->>Disk: Write cache_index.json
    Manager-->>Caller: Documentation path or cache miss
```

The frontend background and cache area contains the Cache Manager alongside background processing. The Cache Manager itself is deliberately limited to index management; queueing, repository processing, documentation generation, and HTTP response behavior belong to their respective frontend modules.

## Configuration

The effective settings are:

| Setting | Default | Effect |
| --- | --- | --- |
| `WebAppConfig.CACHE_DIR` | `./output/cache` | Directory created and used for the index. |
| `WebAppConfig.CACHE_EXPIRY_DAYS` | `365` | Age threshold applied to `created_at`. |

Because constructor arguments use `or` when selecting defaults, a falsey `cache_dir` or `cache_expiry_days` does not become an explicit configuration value. It falls back to the corresponding `WebAppConfig` value instead.

## Operational Considerations

- **Artifact lifecycle:** Expiration and removal affect metadata only. Separate cleanup is required if documentation files must be reclaimed.
- **Path validity:** A cache hit does not check whether `docs_path` exists. Consumers should validate the path before serving or opening it if storage can be modified independently.
- **URL consistency:** Use a canonical repository URL at all call sites if equivalent URL spellings should share a cache entry.
- **Index durability:** Save errors are logged rather than raised. Monitor logs when cache persistence is important.
- **Corruption recovery:** A malformed index is renamed with a timestamp suffix, and the manager starts empty. Preserve those backup files when investigating data loss.
- **Concurrency:** The implementation provides no locking or atomic-update coordination. Concurrent processes writing the same index may overwrite one another or expose partial-write behavior depending on the file-manager implementation.
- **Expiration semantics:** Expiration is based on creation time, not last access time. Accessing an entry does not extend its lifetime.
- **Hash collisions:** The 16-character truncated digest is the sole key. SHA-256 makes accidental collisions unlikely, but the index does not explicitly detect them.

## Typical Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Initialized
    Initialized --> Empty: No index file
    Initialized --> Loaded: Valid index file
    Initialized --> Recovered: Invalid index file
    Recovered --> Empty: Backup attempted
    Loaded --> Hit: Entry exists and is fresh
    Loaded --> Miss: Entry absent
    Loaded --> Expired: Entry is too old
    Empty --> Populated: Add documentation entry
    Miss --> Populated: Generate and add documentation
    Expired --> Populated: Generate and add documentation
    Hit --> Loaded: Persist access timestamp
    Populated --> Loaded: Persist new index
```

In a normal request flow, a caller first checks the cache. A hit returns the recorded documentation path. A miss or expired entry requires the broader documentation-generation workflow to produce documentation, after which the caller registers the new path with `add_to_cache()`.

## Failure Handling Summary

| Operation | Failure behavior |
| --- | --- |
| Cache directory creation | Propagates filesystem errors from directory creation. |
| Index load | Logs the error, attempts a timestamped backup, then resets the index. |
| Index backup | Logs a secondary error if renaming fails. |
| Index save | Logs the error and returns without raising it. |
| Missing repository entry | Returns `None` or performs no removal. |
| Expired repository entry | Removes metadata and returns `None`. |

## Extension Guidance

Changes to the Cache Manager should preserve the relationship between the hash key, `repo_url_hash`, and the serialized `CacheEntry` fields. If expiration becomes access-based, migration behavior should be considered because existing entries contain both timestamps but current semantics use `created_at`. If artifact deletion is introduced, it should be separated from index removal or clearly documented because the current API only manages metadata.
