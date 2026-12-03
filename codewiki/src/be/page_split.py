"""Keep every page's source within a budget, whatever the clustering answered.

A page's prompt carries the whole of every file its components come from. Clustering judges a module by its
components' own code, and when the model leaves most components out of its answer they are placed by file path,
which can put thousands into one module: openframe-oss-lib's `jetstream-stream-requests-and-builders` held about 2,000
components from nats.rs, a 1.7M-token page past every model's window. After clustering, a leaf module whose files
exceed CODEWIKI_PAGE_SOURCE_TOKENS (default 120,000) is split, by file and in path order, into child modules that each
fit. A single file over the budget is a page of its own: a file is never cut.
"""

import logging
import os
import re
from typing import Any, Dict, List

from codewiki.src.be.utils import count_tokens
from codewiki.src.utils import file_manager

logger = logging.getLogger(__name__)


def page_source_budget() -> int:
    try:
        return int(os.environ.get("CODEWIKI_PAGE_SOURCE_TOKENS", "") or 120000)
    except ValueError:
        return 120000


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "part"


def split_oversized_pages(module_tree: Dict[str, Any], components: Dict[str, Any], budget: int | None = None) -> int:
    """Split, in place, every leaf module whose files hold more than `budget` tokens. Returns how many were split."""
    budget = budget or page_source_budget()
    file_tokens: Dict[str, int] = {}

    def tokens_of(path: str) -> int:
        if path not in file_tokens:
            try:
                file_tokens[path] = count_tokens(file_manager.load_text(path))
            except (OSError, UnicodeDecodeError):
                file_tokens[path] = 0
        return file_tokens[path]

    split = 0

    def walk(tree: Dict[str, Any]) -> None:
        nonlocal split
        for name, info in list(tree.items()):
            children = info.get("children") or {}
            if children:
                walk(children)
                continue
            by_file: Dict[str, List[str]] = {}
            for fqdn in info.get("components", []):
                comp = components.get(fqdn)
                if comp is not None:
                    by_file.setdefault(comp.file_path, []).append(fqdn)
            if sum(tokens_of(f) for f in by_file) <= budget or len(by_file) < 2:
                continue
            groups: List[List[str]] = [[]]
            used = 0
            for path in sorted(by_file, key=lambda f: getattr(components[by_file[f][0]], "relative_path", f)):
                size = tokens_of(path)
                if groups[-1] and used + size > budget:
                    groups.append([])
                    used = 0
                groups[-1].append(path)
                used += size
            parts: Dict[str, Any] = {}
            for files in groups:
                first = getattr(components[by_file[files[0]][0]], "relative_path", files[0])
                stem = _slug(os.path.splitext(os.path.basename(first))[0])
                child = f"{name}-{stem}"
                n = 2
                while child in parts or child in tree:
                    child, n = f"{name}-{stem}-{n}", n + 1
                parts[child] = {
                    "path": os.path.dirname(first),
                    "components": [fqdn for f in files for fqdn in by_file[f]],
                    "children": {},
                }
            info["children"] = parts
            split += 1
            logger.info(f"✂️  {name}: {sum(tokens_of(f) for f in by_file):,} tokens of source in {len(by_file)} files, "
                        f"split into {len(parts)} pages of at most {budget:,}")

    walk(module_tree)
    return split
