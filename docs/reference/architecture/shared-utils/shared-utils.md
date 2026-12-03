# Shared Utils

The Shared Utils module provides the file-system persistence primitives used by CodeWiki's backend and web application. Its single public abstraction, `FileManager`, centralizes directory creation, JSON serialization, and text-file I/O behind small synchronous methods. A module-level `file_manager` instance is also provided for callers that prefer an already-created utility object.

Source: [Shared Utils implementation](https://github.com/flamingo-stack/CodeWiki/blob/main/codewiki/src/utils.py)

## Purpose and Scope

Shared Utils is intentionally narrow. It does not implement repository analysis, job orchestration, caching policy, validation, or concurrency control. Instead, it supplies predictable low-level operations that higher-level modules can compose when they need to:

- Create nested output directories before writing generated artifacts.
- Persist Python data structures as human-readable JSON.
- Read optional JSON state without treating a missing file as an error.
- Write and read plain text documents.

The implementation uses Python's standard `os`, `json`, and `typing` modules and performs synchronous local file-system operations.

## Architecture Overview

```mermaid
flowchart LR
    Backend["Backend modules"] --> FileManager["FileManager"]
    WebApp["Web application modules"] --> FileManager
    FileManager --> Directory["Directories"]
    FileManager --> JsonFiles["JSON files"]
    FileManager --> TextFiles["Text files"]
    FileManager --> StandardLibrary["Python standard library"]
```

The module has no persistence service or database boundary. Callers provide paths, and `FileManager` delegates directly to the operating system and JSON encoder/decoder.

## Components

### FileManager

`FileManager` is a stateless class whose methods are all `@staticmethod` functions. It exposes five operations:

| Method | Input | Result | Behavior |
| --- | --- | --- | --- |
| `ensure_directory(path)` | Directory path | `None` | Creates the requested directory and missing parents; succeeds when it already exists. |
| `save_json(data, filepath)` | Any JSON-serializable value and file path | `None` | Opens the destination for writing and serializes the value with four-space indentation. Existing content is replaced. |
| `load_json(filepath)` | File path | Optional dictionary annotation | Returns `None` when the path does not exist; otherwise parses and returns the JSON value. |
| `save_text(content, filepath)` | String content and file path | `None` | Opens the destination for writing and writes the supplied text. Existing content is replaced. |
| `load_text(filepath)` | File path | String | Reads and returns the complete file contents. |

Although `load_json` is annotated as returning `Optional[Dict[str, Any]]`, the JSON decoder can technically return any JSON value, including a list, string, number, boolean, or `null`. Callers should therefore pass and consume values consistently with the data contract they establish.

### Module-Level `file_manager`

The module creates `file_manager = FileManager()` after the class definition. Because the methods are static, the instance does not hold state; it is a convenience façade for code that imports an object rather than invoking class methods.

## Data Flow

```mermaid
flowchart TD
    Caller["Calling module"] --> Operation{{"Select operation"}}
    Operation --> DirectoryOp["ensure_directory"]
    Operation --> JsonWrite["save_json"]
    Operation --> JsonRead["load_json"]
    Operation --> TextWrite["save_text"]
    Operation --> TextRead["load_text"]
    DirectoryOp --> OS["Operating system"]
    JsonWrite --> Encoder["JSON encoder"]
    Encoder --> OS
    JsonRead --> Exists{{"Path exists?"}}
    Exists -->|"No"| Missing["Return None"]
    Exists -->|"Yes"| Decoder["JSON decoder"]
    Decoder --> Value["Return decoded value"]
    TextWrite --> OS
    TextRead --> OS
    OS --> FileSystem["Local file system"]
```

### Directory Creation

`ensure_directory` calls `os.makedirs(path, exist_ok=True)`. This creates missing parent directories recursively and does not fail merely because the target directory already exists. It does not create a parent directory for a file path automatically; callers should pass the directory itself or ensure the file's parent directory separately.

### JSON Persistence

`save_json` opens the destination in write mode and calls `json.dump` with `indent=4`. This produces readable JSON, but it also truncates an existing file before serialization begins. The value must be supported by Python's JSON encoder unless the caller supplies a different serialization layer outside this module.

`load_json` first checks `os.path.exists`. A missing path returns `None` without opening a file. Existing paths are opened and decoded with `json.load`; malformed JSON, permission failures, directory paths, and other I/O errors are not caught by the utility and propagate to the caller.

### Text Persistence

`save_text` and `load_text` use Python's default `open` behavior. They replace existing text when saving and return the complete contents when loading. The implementation does not specify an explicit encoding, newline policy, atomic-write strategy, locking, or file permissions.

## Operational Process Flows

### Persisting Generated Data

```mermaid
sequenceDiagram
    participant Caller as Calling module
    participant Manager as FileManager
    participant OS as Operating system
    participant Disk as Local file system
    Caller->>Manager: ensure_directory(output directory)
    Manager->>OS: os.makedirs(path, exist_ok=True)
    OS->>Disk: Create missing directories
    Caller->>Manager: save_json(data, filepath)
    Manager->>OS: Open file in write mode
    OS->>Disk: Replace or create file
    Manager->>OS: Serialize JSON with four-space indentation
    OS-->>Manager: Complete write
    Manager-->>Caller: Return None
```

### Loading Optional JSON State

```mermaid
flowchart TD
    Start["Request JSON state"] --> Check["Check path existence"]
    Check -->|"Missing"| NoneResult["Return None"]
    Check -->|"Present"| Open["Open file for reading"]
    Open --> Decode["Decode JSON"]
    Decode --> Success{{"Decode succeeds?"}}
    Success -->|"Yes"| ReturnValue["Return decoded value"]
    Success -->|"No"| Propagate["Propagate decoding or I/O error"]
```

## Integration Guidance

Higher-level components should treat Shared Utils as an infrastructure helper and keep application policy outside it. For example:

1. A caller determines the output location and invokes `ensure_directory` for the containing directory.
2. The caller chooses JSON or text based on the artifact format.
3. The caller handles domain-specific validation, retries, error reporting, and cleanup.
4. The caller interprets `None` from `load_json` as a missing-file condition, not as proof that a file was empty or invalid.

The module can be used by the CLI, documentation-generation, dependency-analysis, frontend, and agent-related areas listed in the module tree when those areas need local artifacts. No direct component dependency was provided for those relationships, so this document does not claim a specific caller or add links to unverified module files.

## Error and Safety Considerations

- **Missing JSON files:** Only `load_json` handles a missing path, returning `None`. `load_text` and the write methods allow the underlying exception to propagate.
- **Malformed JSON:** Parsing errors are not caught. Callers that consume user-controlled or externally generated files should validate or catch decoding errors.
- **Serialization failures:** Non-JSON-serializable objects cause `json.dump` to raise an exception.
- **Permissions and paths:** Access errors, invalid paths, and attempts to read directories are delegated to the operating system.
- **Overwrite behavior:** Both save methods open files in write mode, so existing contents are replaced rather than appended.
- **Partial writes:** Writes are not atomic. A failure during serialization or writing can leave a partial destination file.
- **Concurrency:** There is no locking or coordination between simultaneous readers and writers.
- **Encoding:** No explicit encoding is selected, so behavior follows the runtime's default text encoding.

## API Usage Examples

### Saving and Loading JSON

```python
from codewiki.src.utils import FileManager

output_directory = "generated/state"
state_path = "generated/state/job.json"

FileManager.ensure_directory(output_directory)
FileManager.save_json({"status": "complete", "count": 3}, state_path)
state = FileManager.load_json(state_path)
```

### Saving and Loading Text

```python
from codewiki.src.utils import file_manager

file_manager.ensure_directory("generated/docs")
file_manager.save_text("# Generated Documentation\n", "generated/docs/index.md")
contents = file_manager.load_text("generated/docs/index.md")
```

## Design Characteristics

- **Stateless:** No configuration or mutable instance state is stored.
- **Synchronous:** Every operation completes before returning.
- **Standard-library based:** No third-party package is required by the implementation.
- **Format-focused:** JSON and plain text are supported; higher-level formats belong in their owning modules.
- **Composable:** Directory creation can be performed independently before any write operation.

## Maintenance Notes

Changes to Shared Utils can affect every caller that relies on file paths, overwrite behavior, JSON formatting, or missing-file semantics. Preserve these contracts unless all consumers are updated together. Any future addition of atomic writes, explicit encodings, validation, or exception translation should be documented as a behavioral change because callers may currently depend on the underlying Python exceptions.
