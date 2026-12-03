## Testing

CodeWiki's test suite is a mix of standalone, root-level integration scripts (`test_*.py`) that exercise the clustering and FQDN-normalization pipeline against live or mocked data, and the `pytest` configuration declared in `pyproject.toml` for package-style tests under a `tests/` directory. Both are described below, together with the conventions the active code rules enforce on every `test_*.py` file.

### Test Structure and Organization

All test files currently live at the repository root (there is no `tests/` directory in the indexed source tree). They fall into a few groups:

| Area | Files | What they check |
|---|---|---|
| Clustering behavior | `test_clustering_debug.py`, `test_clustering_forced.py`, `test_clustering_real.py`, `test_clustering_simple.py`, `test_clustering_proof.py`, `test_clustering_local.py` | Calls `cluster_modules` from `codewiki/src/be/cluster_modules.py` with synthetic `Node` components and inspects the resulting module tree, forcing an LLM call by lowering `max_token_per_module` or increasing component counts |
| ID normalization and validation | `test_clustering_integration.py`, `test_clustering_validation.py`, `test_id_based_clustering.py`, `test_fqdn_normalization.py`, `test_short_id_normalization.py`, `test_normalization_simple.py`, `test_component_name_forms.py` | Exercise `create_component_id_map`, `normalize_component_ids_by_lookup`, and `normalize_component_id_list` against valid, malformed, quoted, out-of-range, and ambiguous component identifiers |
| Component naming and module disambiguation | `test_component_name_forms.py`, `test_module_disambiguation.py`, `test_subdirectory_fix.py` | Verify that components can be resolved by their FQDN, by numeric ID, or by dotted name forms, and that module names stay unambiguous across subdirectories |
| Configuration | `test_local_config.py` | Validates `Config` construction and option resolution from `codewiki/src/config.py` |
| Logging/diagnostics | `test_with_logging.py` | Runs a scenario with verbose logging enabled for manual inspection |
| Verification scripts | `verify_fqdn_implementation.py` | A standalone verification script (not a `pytest`-style test) that re-checks the FQDN fix described in `FQDN_NORMALIZATION_FIX.py` |

The functions under test live mainly in:

- `codewiki/src/be/cluster_modules.py` — `cluster_modules`, `create_component_id_map`, `normalize_component_ids_by_lookup`, `normalize_component_id_list`, `component_name_forms`
- `codewiki/src/config.py` — the `Config` object used across the CLI, web, analysis, orchestration, and generation workflows (see [Core Configuration](../../reference/architecture/core-config/core-config.md))
- `codewiki/src/be/dependency_analyzer/models/core.py` — the `Node` model used to build synthetic test components

> Two distinct testing idioms coexist in this codebase. Root-level `test_*.py` scripts follow a **non-`pytest`, non-`assert`** convention described below (the `TestResults` accumulator). Files such as `test_fqdn_normalization.py` and `test_component_name_forms.py`, however, use plain `assert` statements and are written to run under `pytest`. Check the top of a given file before adding to it, and follow its existing idiom rather than mixing the two.

### Running Tests

#### Installing Test Dependencies

The `dev` extra in `pyproject.toml` declares the testing toolchain:

```bash
pip install -e ".[dev]"
```

This installs `pytest>=7.4.0`, `pytest-cov>=4.1.0`, `pytest-asyncio>=0.21.0`, plus `black`, `mypy`, and `ruff` for linting and type-checking. `requirements.txt` is the broader runtime dependency set used for the full application (LLM providers, Tree-sitter grammars, FastAPI, etc.) and should also be installed when running integration-style tests that exercise the real pipeline.

#### Running `pytest`-Style Tests

`pyproject.toml` configures `pytest` as follows:

```toml
[tool.pytest.ini_options]
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
addopts = "-v --cov=codewiki --cov-report=term-missing"
```

To run the suite with this configuration:

```bash
pytest
```

Because `testpaths` points at `tests` (a directory not present in the indexed source tree), running bare `pytest` from the repository root will not currently discover the root-level `test_*.py` files. To run an individual `pytest`-style script directly (for example, one using plain `assert` statements like `test_fqdn_normalization.py` or `test_component_name_forms.py`), point `pytest` at the file explicitly:

```bash
pytest test_fqdn_normalization.py -v
pytest test_component_name_forms.py -v
```

With coverage, matching the `addopts` defined in `pyproject.toml`:

```bash
pytest test_fqdn_normalization.py --cov=codewiki --cov-report=term-missing
```

#### Running the Standalone Integration Scripts

The `TestResults`-based scripts (see the rules in the section below) are plain Python programs, not `pytest` modules — run them directly with the interpreter:

```bash
python3 test_clustering_integration.py
python3 test_clustering_validation.py
python3 test_component_name_forms.py
```

Several of the clustering scripts call a real or configured LLM provider and read credentials from `.env.local` via `python-dotenv`, falling back to environment variables such as `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `CLUSTER_API_KEY`, `MAIN_API_KEY`, and `FALLBACK_API_KEY`. For example, `test_clustering_local.py` exits early with an error if neither `OPENAI_API_KEY` nor `MAIN_API_KEY` is set:

```bash
export OPENAI_API_KEY='your-key-here'
python3 test_clustering_local.py
```

Some scripts accept a target repository to analyze through an environment variable instead of a hardcoded path — `CODEWIKI_TEST_REPO` (`test_clustering_debug.py`, `test_clustering_local.py`) or `TEST_REPO_PATH` (`test_clustering_forced.py`, `test_clustering_real.py`, `test_clustering_proof.py`, `test_clustering_simple.py`):

```bash
export CODEWIKI_TEST_REPO=/path/to/a/sample/repo
python3 test_clustering_debug.py
```

Each of these scripts exits with status `0` on success and a non-zero status when any recorded test failed, which makes them usable as CI gate steps even outside `pytest`.

### Writing New Tests

Four active code rules govern `test_*.py` files in this repository (also applicable to `test-multi-path/**/*.py` where present). Follow them for any new root-level test script.

#### 1. Use the `TestResults` Accumulator, Not `assert`/`pytest` (CODEWIKI-009)

Standalone integration scripts matching `test_*.py` must define or reuse a `TestResults` class exposing `add_test(name, passed, details)` and `print_summary()`, and must **not** use bare `assert` statements or the `pytest` framework. Every test function should accept a `TestResults` instance and call `add_test(...)` on every success and failure path, and the script's entry point must call `print_summary()` and exit non-zero when any test failed.

`test_clustering_integration.py` and `test_clustering_validation.py` show the canonical shape:

```python
class TestResults:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.tests = []

    def add_test(self, name: str, passed: bool, details: str = ""):
        self.tests.append({"name": name, "passed": passed, "details": details})
        if passed:
            self.passed += 1
        else:
            self.failed += 1

    def print_summary(self):
        print(f"FINAL SCORE: {self.passed}/{self.passed + self.failed} tests passed")
        return self.failed == 0
```

A test function then looks like this (adapted from `test_clustering_integration.py`):

```python
def test_valid_integer_ids(results: TestResults):
    """Test 2: Valid integer IDs (should pass without warnings)"""
    try:
        id_to_fqdn, _ = create_component_id_map(SAMPLE_COMPONENTS)
        module_tree = {"Auth Module": {"components": [0, 1, 2], "description": "..."}}
        normalized, log_output = normalize_test(module_tree, id_to_fqdn)

        if "❌" in log_output or "⚠️" in log_output:
            results.add_test("Valid Integer IDs", False, f"Unexpected warnings: {log_output}")
            return

        results.add_test("Valid Integer IDs", True, "Correctly normalized valid IDs")
    except Exception as e:
        results.add_test("Valid Integer IDs", False, f"Exception: {str(e)}")
```

> `test_fqdn_normalization.py` and `test_component_name_forms.py` predate or diverge from this rule and use plain `assert` under `pytest` instead. When adding a *new* root-level script, prefer the `TestResults` pattern so the automated reviewer does not flag it; only extend the `assert`-based files if you are adding closely related cases to them.

#### 2. Add the Repository Root to `sys.path` Before Importing `codewiki` (CODEWIKI-009-2, CODEWIKI-010)

Because these scripts live outside the installed package, each one must prepend the repository root to `sys.path`, computed dynamically from `__file__`, before any `codewiki.*` import:

```python
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from codewiki.src.be.cluster_modules import cluster_modules
from codewiki.src.config import Config
```

This must be the very first non-stdlib action in the file — never a hardcoded absolute path, so the script works regardless of the working directory it is invoked from. Every one of the clustering test scripts (`test_clustering_debug.py`, `test_clustering_forced.py`, `test_clustering_local.py`, `test_clustering_real.py`, `test_clustering_simple.py`) follows this pattern with `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` or the `pathlib`-based equivalent `sys.path.insert(0, str(Path(__file__).parent))` seen in `test_clustering_integration.py`.

#### 3. Use the `::` Separator for Component Fully Qualified Identifiers (CODEWIKI-005-2)

Any test code that constructs, validates, or normalizes component IDs for the dependency graph or clustering system must use the `<dotted.module.path>::<ComponentName>` format — a double colon separating the module path from the component name. IDs using only dots are invalid and must be rejected or flagged. This is exercised directly in `test_clustering_integration.py`'s `SAMPLE_COMPONENTS` fixture:

```python
SAMPLE_COMPONENTS = {
    "openframe.auth.service::AuthService": MockNode(
        "openframe.auth.service::AuthService", "AuthService", "auth/service.py"
    ),
    "openframe.controllers.user::UserController": MockNode(
        "openframe.controllers.user::UserController", "UserController", "controllers/user.py"
    ),
}
```

`test_component_name_forms.py` tests the resolution behavior around this format directly, including the case where a model names a component by its module path and the full `::ComponentName` form, and the case where any other spelling (a bare class name, a path prefix, or an unmapped number) fails to resolve:

```python
def test_anything_else_is_not_guessed():
    resolved, _, failed = normalize_component_id_list(
        ["CustomerController", f"{LIB}.controller", "controller.CustomerController", 999],
        ID_TO_FQDN,
        components=COMPONENTS,
    )
    assert resolved == []
    assert failed == 4
```

#### Patterns Worth Reusing

- **Synthetic `Node` fixtures.** Several clustering scripts build `Node` instances directly (from `codewiki/src/be/dependency_analyzer/models/core.py`) rather than analyzing a real repository, which keeps the test fast and deterministic:

  ```python
  components["0"] = Node(
      id="0", name="AuthController", component_type="class",
      file_path=f"{test_repo}/test/AuthController.java",
      relative_path="test/AuthController.java", language="java",
  )
  ```

- **`Config` via its constructor, with every provider field explicit.** Tests build a `Config` with explicit `main_model`, `cluster_model`, `fallback_model`, and matching `*_api_key`/`*_base_url` triples, generally reading credentials from the environment so no secret is hardcoded:

  ```python
  config = Config(
      repo_path=test_repo,
      output_dir="/tmp/codewiki_test",
      dependency_graph_dir="/tmp/codewiki_test/deps",
      docs_dir="/tmp/codewiki_test/docs",
      max_depth=2,
      main_model=os.getenv("MAIN_MODEL", "gpt-4o"),
      cluster_model=os.getenv("CLUSTER_MODEL", "gpt-4o"),
      fallback_model=os.getenv("FALLBACK_MODEL", "claude-opus-4-5-20251101"),
      cluster_api_key=os.getenv("CLUSTER_API_KEY", os.getenv("OPENAI_API_KEY", "")),
      main_api_key=os.getenv("MAIN_API_KEY", os.getenv("OPENAI_API_KEY", "")),
      fallback_api_key=os.getenv("FALLBACK_API_KEY", os.getenv("ANTHROPIC_API_KEY", "")),
      cluster_base_url=os.getenv("CLUSTER_BASE_URL", "https://api.openai.com/v1"),
      main_base_url=os.getenv("MAIN_BASE_URL", "https://api.openai.com/v1"),
      fallback_base_url=os.getenv("FALLBACK_BASE_URL", "https://api.anthropic.com/v1"),
  )
  ```

- **Forcing the LLM path with `max_token_per_module`.** `test_clustering_forced.py` and `test_clustering_proof.py` set `max_token_per_module` very low (for example `50`) so that `cluster_modules` is guaranteed to invoke the configured model rather than taking a trivial code path, which is useful when the behavior under test only triggers above a certain component count or token budget.

- **Log-capture decorator for warning assertions.** `test_clustering_integration.py` defines a `capture_log_warnings` decorator that attaches a `StringIO`-backed `logging.StreamHandler` to the `codewiki.src.be.cluster_modules` logger, letting a test assert on the presence or absence of warning markers (`❌`, `⚠️`) without depending on return values alone.

When adding a new test for clustering or normalization logic, decide first whether it belongs beside the `TestResults`-based scripts (CODEWIKI-009 family) or beside the `pytest`/`assert`-based pair (`test_fqdn_normalization.py`, `test_component_name_forms.py`), and keep the file internally consistent with whichever idiom it adopts.

### Coverage Requirements

`pyproject.toml` wires coverage reporting into the default `pytest` invocation via `addopts`:

```toml
addopts = "-v --cov=codewiki --cov-report=term-missing"
```

This means any `pytest` run against files under `testpaths` reports line coverage for the `codewiki` package and prints the missing line ranges in the terminal. `pytest-cov>=4.1.0` is declared under the `dev` optional-dependency group alongside `pytest` and `pytest-asyncio`, so installing `pip install -e ".[dev]"` is sufficient to produce coverage output locally:

```bash
pytest --cov=codewiki --cov-report=term-missing
```

There is no numeric coverage threshold (such as `--cov-fail-under`) declared in `pyproject.toml`; `addopts` only requests a report. Because the root-level `test_*.py` scripts are standalone programs rather than `pytest` modules, running them directly with `python3` does not feed into this coverage report — to measure their coverage of `codewiki`, invoke them through `pytest` against the specific file, or wrap the invocation with `coverage run`:

```bash
coverage run --source=codewiki test_clustering_integration.py
coverage report -m
```

For day-to-day development, treat the `--cov-report=term-missing` output as the signal for which lines in `codewiki/src/be/cluster_modules.py` and related modules remain unexercised by the `pytest`-style tests, and prefer adding a case to one of the existing `test_*.py` files (following the applicable rule above) over introducing a new, differently structured test file.
