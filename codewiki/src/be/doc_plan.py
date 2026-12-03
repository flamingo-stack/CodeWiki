"""Plan a documentation run before paying for it.

The clustering call is cheap; generating the pages is the run's hours and money. With CODEWIKI_PLAN_ONLY=1 the
generator stops after clustering and this module builds, without sending, the prompt of every page in the order the
run would write them (leaf pages, then parent overviews, then the repository overview), and reports what the run
would do: how many pages, the largest prompt against each model's window, the input tokens in all, the time against
the job limit, and which directories the components come from. openframe-oss-lib's first two full runs found their
problems at hour 6 (a clustering answer thrown away for one bad id; every page's prompt holding the whole tree),
problems a plan shows in minutes.
"""

import json
import logging
import os
from collections import Counter
from typing import Any, Dict, List

from codewiki.src.be.prompt_template import (
    format_leaf_system_prompt,
    format_module_overview_prompt,
    format_repo_overview_prompt,
    format_system_prompt,
    format_user_prompt,
)
from codewiki.src.be.utils import count_tokens, is_complex_module

logger = logging.getLogger(__name__)

PLAN_FILENAME = "documentation_plan.json"
# The plan's analysis, for the generation that follows it in the same run. Deleted once read, so it is never committed.
ANALYSIS_CACHE_FILENAME = ".codewiki_analysis.pkl"


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, "") or default)
    except ValueError:
        return default


def plan_only() -> bool:
    return os.environ.get("CODEWIKI_PLAN_ONLY", "").strip().lower() in ("1", "true", "yes")


def _overview_structure(module_tree: Dict[str, Any], module_path: List[str], page_chars: int) -> Dict[str, Any]:
    """The tree an overview prompt is given (DocumentationGenerator.build_overview_structure), with each direct child's
    page stood in for by `page_chars` characters, since no page is written in a plan."""
    from copy import deepcopy
    from codewiki.src.be.documentation_generator import counted_components
    tree = counted_components(deepcopy(module_tree))
    info: Any = tree
    for depth, part in enumerate(module_path):
        info = info[part]
        if depth < len(module_path) - 1:
            info = info.get("children", {})
        else:
            info["is_target_for_overview_generation"] = True
    if "children" in info:
        info = info["children"]
    from codewiki.src.be.documentation_generator import overview_page_limit, page_opening
    # Stand-in prose, not one repeated letter: a repeated letter tokenizes far more densely than a page.
    stand_in = ("The module handles requests, validates input and returns results to its callers. " * (page_chars // 80 + 1))[:page_chars]
    limit = overview_page_limit(len(info))
    for child in info.values():
        child["docs"] = page_opening(stand_in, limit)
    return tree


def build_plan(module_tree: Dict[str, Any], components: Dict[str, Any], processing_order: List[tuple],
               custom_instructions: str | None) -> Dict[str, Any]:
    page_chars = _int_env("CODEWIKI_PLAN_PAGE_CHARS", 12000)
    pages: List[Dict[str, Any]] = []

    def node_at(path: List[str]) -> Dict[str, Any]:
        info: Any = module_tree
        for depth, part in enumerate(path):
            info = info[part]
            if depth < len(path) - 1:
                info = info.get("children", {})
        return info

    for module_path, module_name in processing_order:
        info = node_at(module_path)
        children = info.get("children") or {}
        if children:
            prompt = format_module_overview_prompt(
                module_name, json.dumps(_overview_structure(module_tree, module_path, page_chars), indent=4))
            pages.append({"path": "/".join(module_path), "kind": "parent", "tokens": count_tokens(prompt)})
            continue
        held = info.get("components", [])
        system = (format_system_prompt if is_complex_module(components, held) else format_leaf_system_prompt)(
            module_name, custom_instructions)
        user = format_user_prompt(module_name, held, components, module_tree)
        pages.append({"path": "/".join(module_path), "kind": "leaf", "components": len(held),
                      "tokens": count_tokens(system) + count_tokens(user)})

    repo_prompt = format_repo_overview_prompt("repository", json.dumps(_overview_structure(module_tree, [], page_chars), indent=4))
    pages.append({"path": "(repository overview)", "kind": "overview", "tokens": count_tokens(repo_prompt)})

    windows = {
        "main": _int_env("CODEWIKI_PLAN_MAIN_WINDOW", 400000),
        "fallback": _int_env("CODEWIKI_PLAN_FALLBACK_WINDOW", 1000000),
    }
    seconds_per_page = _int_env("CODEWIKI_PLAN_SECONDS_PER_PAGE", 45)
    limit_seconds = _int_env("CODEWIKI_PLAN_LIMIT_SECONDS", 5 * 3600)
    tokens = [p["tokens"] for p in pages]
    over = {name: [p["path"] for p in pages if p["tokens"] > window] for name, window in windows.items()}

    # Where the components come from, two directory levels deep: a generated or vendored folder shows up here.
    dirs = Counter()
    for fqdn, comp in components.items():
        rel = getattr(comp, "relative_path", "") or ""
        parts = rel.split("/")
        dirs["/".join(parts[:3]) if len(parts) > 3 else "/".join(parts[:-1]) or "."] += 1
    generated = sum(1 for comp in components.values() if "generated" in (getattr(comp, "relative_path", "") or "").lower())

    concurrency = max(1, _int_env("CODEWIKI_CONCURRENCY", 6))
    estimate_seconds = len(pages) * seconds_per_page // concurrency
    # A problem stops the run before a page is paid for; a warning is reported and the run goes on.
    problems = []
    warnings = []
    if over["fallback"]:
        problems.append(f"{len(over['fallback'])} prompt(s) exceed the fallback model's window of {windows['fallback']} tokens")
    elif over["main"]:
        warnings.append(f"{len(over['main'])} prompt(s) exceed the main model's window of {windows['main']} tokens and will be written by the fallback model")
    if estimate_seconds > limit_seconds:
        problems.append(f"about {estimate_seconds // 60} minutes of pages at {seconds_per_page}s each, {concurrency} at a time, past the "
                        f"{limit_seconds // 60}-minute budget")
    if generated:
        warnings.append(f"{generated} component(s) come from files whose path says 'generated'")

    return {
        "pages": len(pages),
        "leaf_pages": sum(1 for p in pages if p["kind"] == "leaf"),
        "parent_pages": sum(1 for p in pages if p["kind"] != "leaf"),
        "components": len(components),
        "prompt_tokens": {"total": sum(tokens), "max": max(tokens) if tokens else 0,
                          "median": sorted(tokens)[len(tokens) // 2] if tokens else 0},
        "largest_prompts": sorted(pages, key=lambda p: -p["tokens"])[:10],
        "over_window": {name: paths[:20] for name, paths in over.items()},
        "estimate_minutes": estimate_seconds // 60,
        "component_dirs": dirs.most_common(15),
        "problems": problems,
        "warnings": warnings,
    }


def write_plan(plan: Dict[str, Any], working_dir: str) -> str:
    path = os.path.join(working_dir, PLAN_FILENAME)
    with open(path, "w") as handle:
        json.dump(plan, handle, indent=2)
    print("")
    print("📐 Documentation plan (nothing generated)")
    print(f"   ├─ Pages: {plan['pages']} ({plan['leaf_pages']} module pages, {plan['parent_pages']} overviews)")
    print(f"   ├─ Components: {plan['components']}")
    t = plan["prompt_tokens"]
    print(f"   ├─ Prompt tokens: {t['total']:,} in all, largest {t['max']:,}, median {t['median']:,}")
    print(f"   ├─ Estimated time: {plan['estimate_minutes']} minutes")
    print(f"   ├─ Largest prompts: " + ", ".join(f"{p['path']} ({p['tokens']:,})" for p in plan["largest_prompts"][:5]))
    print(f"   ├─ Components by directory: " + ", ".join(f"{d} ({n})" for d, n in plan["component_dirs"][:8]))
    for warning in plan["warnings"]:
        print(f"   ├─ ⚠️  {warning}")
    if plan["problems"]:
        print("   └─ ❌ Problems (the run would fail or not finish):")
        for problem in plan["problems"]:
            print(f"      ├─ {problem}")
    else:
        print("   └─ ✅ No problem stops this run")
    print(f"   Plan written to {path}")
    return path


def _repo_state(repo_path: str) -> str:
    """What the analysis was of: the checkout's HEAD and whether its tree is clean. A reused analysis must be of the
    same files."""
    import subprocess
    try:
        head = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30).stdout.strip()
        dirty = subprocess.run(["git", "-C", str(repo_path), "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, timeout=60).stdout
        import hashlib
        return f"{head}:{hashlib.sha256(dirty.encode()).hexdigest()}"
    except Exception:
        return ""


def save_analysis(path: str, repo_path: str, components: Dict[str, Any], leaf_nodes: List[str]) -> None:
    import pickle
    state = _repo_state(repo_path)
    if not state:
        return
    try:
        with open(path, "wb") as handle:
            pickle.dump({"state": state, "components": components, "leaf_nodes": leaf_nodes}, handle)
    except Exception as error:
        logger.warning(f"Could not save the plan's analysis ({error}); generation will analyse again")


def load_saved_analysis(path: str, repo_path: str):
    """The plan's analysis when it is of the same checkout, else None. The file is deleted either way."""
    import pickle
    if not os.path.exists(path):
        return None
    try:
        with open(path, "rb") as handle:
            saved = pickle.load(handle)
    except Exception:
        saved = None
    finally:
        os.remove(path)
    if not saved or saved.get("state") != _repo_state(repo_path):
        return None
    # The pages read each component's file: an analysis whose files are gone (an upstream download folder cleaned
    # away) is analysed again rather than reused.
    if any(not os.path.exists(getattr(c, "file_path", "") or "") for c in saved["components"].values()):
        return None
    return saved["components"], saved["leaf_nodes"]
