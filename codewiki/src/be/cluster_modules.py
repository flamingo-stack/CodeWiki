"""
Module clustering pipeline for CodeWiki.

This module groups leaf-level code components (classes, functions, files)
into higher-level "modules" using LLM-driven clustering. It builds an
integer ID <-> FQDN mapping for components so the LLM prompt/response can
operate on compact integer IDs instead of full fully-qualified names,
normalizes the LLM's returned component IDs back to FQDNs, and recursively
clusters sub-modules until each unit fits under the configured token budget.

Also includes a small backward-compatibility layer for functions that were
used by the older short-ID based clustering approach.
"""
from typing import List, Dict, Any, Optional
from collections import defaultdict
import logging
import traceback
logger = logging.getLogger(__name__)

from codewiki.src.be.dependency_analyzer.models.core import Node
from codewiki.src.be.dependency_analyzer.validation import validate_components_before_clustering
from codewiki.src.be.llm_services import call_llm
from codewiki.src.be.utils import count_tokens
from codewiki.src.config import Config
from codewiki.src.be.prompt_template import format_cluster_prompt


def extract_module_hint(fqdn: str) -> str:
    """
    Extract module name from FQDN for human readability.

    Examples:
        "openframe-oss-lib.openframe-api-service-core..." → "api-service"
        "main-repo.src/services/auth.py::AuthService" → "auth"
    """
    if '::' not in fqdn:
        logger.warning(
            f"FQDN '{fqdn}' does not conform to the required 'module.path::ClassName' "
            f"format (missing '::' separator); rejecting dot-only FQDN for module hint extraction"
        )
        return "unknown"

    # Only operate on the module/path portion before the '::' separator
    module_part = fqdn.split('::')[0]

    # Strategy 1: Look for service-like patterns (openframe-api-service → api-service)
    parts = module_part.split('.')
    for part in parts:
        if '-service' in part or '-api' in part:
            # Extract meaningful part (e.g., "openframe-api-service" → "api-service")
            segments = part.split('-')
            if len(segments) >= 2:
                return '-'.join(segments[-2:])

    # Strategy 2: Extract from file path (src/services/auth.py → auth)
    path_parts = module_part.replace('\\', '/').split('/')
    for part in reversed(path_parts):
        if part and part not in ['src', 'main', 'java', 'com']:
            return part.replace('.py', '').replace('.java', '').replace('.ts', '')

    # Fallback: Use first segment
    return parts[0] if parts else "unknown"


def extract_package_hint(fqdn: str) -> str:
    """
    Extract package/category from FQDN for human readability.

    Examples:
        "...src.main.java.com.example.api.controller.Class" → "controller"
        "main-repo.src/models/device.py::DeviceModel" → "models"
    """
    if '::' not in fqdn:
        logger.warning(
            f"FQDN '{fqdn}' does not conform to the required 'module.path::ClassName' "
            f"format (missing '::' separator); rejecting dot-only FQDN for package hint extraction"
        )
        return "core"

    # Only operate on the module/path portion before the '::' separator
    module_part = fqdn.split('::')[0]

    # Strategy 1: Look for common package patterns
    common_packages = ['controller', 'service', 'repository', 'model', 'dto',
                      'config', 'util', 'helper', 'handler', 'processor']

    module_part_lower = module_part.lower()
    for pkg in common_packages:
        if pkg in module_part_lower:
            return pkg

    # Strategy 2: Extract from file path structure
    path_parts = module_part.replace('\\', '/').split('/')
    # Look for meaningful directory names
    for part in reversed(path_parts[:-1]):  # Skip filename
        if part and part not in ['src', 'main', 'java', 'com', 'org']:
            return part

    # Fallback: Extract from dotted module path
    parts = module_part.split('.')
    if len(parts) >= 2:
        return parts[-2]

    return "core"


def create_component_id_map(components: Dict[str, Node]) -> tuple[Dict[int, str], Dict[str, str]]:
    """
    Create bidirectional ID mapping for components.

    Returns:
        - id_to_fqdn: {0: "full.path.ClassName", 1: ...}
        - id_descriptions: {"0": "ClassName (module-name, package)", ...}
    """
    id_to_fqdn = {}
    id_descriptions = {}

    logger.info("🔢 Creating component ID mapping")

    for idx, (fqdn, component_data) in enumerate(sorted(components.items())):
        id_to_fqdn[idx] = fqdn

        # Extract human-readable parts
        if '::' in fqdn:
            class_name = fqdn.split('::')[-1]
        else:
            class_name = fqdn.split('.')[-1]

        module_hint = extract_module_hint(fqdn)
        package_hint = extract_package_hint(fqdn)

        # Create concise description
        id_descriptions[str(idx)] = f"{class_name} ({module_hint}, {package_hint})"

    logger.info(f"   ✅ Created {len(id_to_fqdn)} component ID mappings")
    logger.debug(f"   Example: 0 → {id_descriptions.get('0', 'N/A')}")

    return id_to_fqdn, id_descriptions


def format_potential_core_components(
    leaf_nodes: List[str],
    components: Dict[str, Node]
) -> tuple[str, str, Dict[int, str], Dict[str, str]]:
    """
    Format the potential core components into a string that can be used in the prompt.
    NOW RETURNS ID-BASED DESCRIPTIONS instead of FQDNs.

    Args:
        leaf_nodes: List of component FQDNs (fully qualified domain names)
        components: Dictionary mapping FQDNs to Node objects

    Returns:
        Tuple of:
        - potential_core_components: ID-based component list (for LLM)
        - potential_core_components_with_code: ID-based with code (for LLM)
        - id_to_fqdn: Mapping from ID to FQDN (for normalization)
        - id_descriptions: Mapping from ID string to human description
    """
    logger.debug(f"📋 Formatting components with ID-based system:")
    logger.debug(f"   ├─ Leaf nodes format: FQDN (e.g., 'main-repo.src/services/auth.py::AuthService')")
    logger.debug(f"   ├─ Components dict keys: FQDN (node.id)")
    logger.debug(f"   └─ Input: {len(leaf_nodes)} leaf nodes, {len(components)} components")

    # Create ID mapping FIRST (before filtering)
    id_to_fqdn, id_descriptions = create_component_id_map(components)

    # Create reverse mapping for quick lookup
    fqdn_to_id = {fqdn: idx for idx, fqdn in id_to_fqdn.items()}

    # Filter out any invalid leaf nodes that don't exist in components
    valid_leaf_nodes = []
    skipped_count = 0
    for leaf_node in leaf_nodes:
        if leaf_node in components:
            valid_leaf_nodes.append(leaf_node)
        else:
            skipped_count += 1
            # Extract namespace from FQDN (e.g., "main-repo" from "main-repo.src/...")
            namespace = ""
            is_deps = False
            if '.' in leaf_node:
                namespace = leaf_node.split('.')[0]
                is_deps = namespace.startswith('deps/')

            # Extract file path if present
            file_hint = ""
            if '::' in leaf_node:
                file_part = leaf_node.split('::')[0]
                file_hint = f" (from {file_part})"

            logger.warning(
                f"Skipping invalid leaf node '{leaf_node}'{file_hint}\n"
                f"   ├─ FQDN format: {leaf_node}\n"
                f"   ├─ Namespace: {namespace or '(unknown)'}\n"
                f"   ├─ Source: {'dependency repo' if is_deps else 'main repo'}\n"
                f"   └─ Reason: Component not found in components dictionary\n"
                f"   └─ Possible causes:\n"
                f"      • File was excluded by filters (tests, specs, node_modules, etc.)\n"
                f"      • Parsing failed for this component\n"
                f"      • Component is from a dependency/external library\n"
                f"      • File extension not supported"
            )

    if skipped_count > 0:
        logger.info(f"📊 Leaf node filtering: {len(valid_leaf_nodes)} valid, {skipped_count} skipped ({len(leaf_nodes)} total)")

    # Group leaf nodes by file
    leaf_nodes_by_file = defaultdict(list)
    for leaf_node in valid_leaf_nodes:
        leaf_nodes_by_file[components[leaf_node].relative_path].append(leaf_node)

    logger.debug(f"   ├─ Valid leaf nodes: {len(valid_leaf_nodes)}")
    logger.debug(f"   └─ Grouped into {len(leaf_nodes_by_file)} files")

    # Build ID-based component lists
    potential_core_components = ""
    potential_core_components_with_code = ""

    for file, leaf_nodes_in_file in sorted(leaf_nodes_by_file.items()):
        potential_core_components += f"# {file}\n"
        potential_core_components_with_code += f"# {file}\n"

        for leaf_node in sorted(leaf_nodes_in_file):
            # Get ID for this FQDN
            comp_id = fqdn_to_id.get(leaf_node)
            if comp_id is None:
                logger.warning(f"   ⚠️  No ID found for {leaf_node}")
                continue

            # Use ID and description instead of FQDN
            comp_desc = id_descriptions[str(comp_id)]
            potential_core_components += f"\t{comp_id}: {comp_desc}\n"
            potential_core_components_with_code += f"\t{comp_id}: {comp_desc}\n"
            potential_core_components_with_code += f"{components[leaf_node].source_code}\n"

    return potential_core_components, potential_core_components_with_code, id_to_fqdn, id_descriptions


def component_name_forms(components: Dict[str, Any]) -> Dict[str, List[str]]:
    """Each exact spelling a model uses to name a component, mapped to the component ids it names.

    A component id is ``<module path>::<Name>`` (``lib.api.controller.CustomerController::CustomerController``).
    Measured on openframe-oss-tenant's documentation run (2026-11-14): asked for numbers, the writing agent returned
    30 components of one sub-module as ``<module path>`` alone, and each was dropped. So three forms resolve: the id,
    the id with ``::`` as ``.``, and the module path (it names the file, so every component of the file).
    """
    forms: Dict[str, List[str]] = defaultdict(list)
    for fqdn in sorted(components):
        spellings = {fqdn}
        if "::" in fqdn:
            module_path, _, _ = fqdn.partition("::")
            spellings.add(fqdn.replace("::", "."))
            spellings.add(module_path)
        for spelling in spellings:
            if fqdn not in forms[spelling]:
                forms[spelling].append(fqdn)
    return dict(forms)


def normalize_component_id_list(
    component_ids: List[Any],
    id_to_fqdn: Dict[int, str],
    components: Optional[Dict[str, Any]] = None,
    context: str = "",
) -> tuple[List[str], int, int]:
    """Resolve one list of LLM-returned component ids to FQDNs.

    The LLM is asked for integer ids, but may return a component's name instead. When ``components`` is supplied,
    a name resolves when it is one of a component id's exact spellings (``component_name_forms``): the id itself,
    the id with ``::`` written as ``.``, or its file's module path (every component of that file). Nothing is
    guessed: any other string is unresolved. Without ``components`` only integer ids in ``id_to_fqdn`` resolve.

    Args:
        component_ids: Raw ids from the LLM response.
        id_to_fqdn: Integer id -> FQDN mapping for this prompt.
        components: Optional component registry, enabling the exact-FQDN path.
        context: Label used in warnings (module or sub-module name).

    Returns:
        (resolved FQDNs, number normalized, number that could not be resolved)
    """
    max_id = len(id_to_fqdn) - 1
    resolved: List[str] = []
    normalized = 0
    failed = 0

    by_form = component_name_forms(components) if components is not None else {}
    for comp_id in component_ids:
        # The LLM sometimes names a component instead of giving its number.
        if isinstance(comp_id, str) and comp_id in by_form:
            resolved.extend(by_form[comp_id])
            normalized += 1
            continue
        try:
            idx = int(comp_id)
        except (ValueError, TypeError) as e:
            logger.warning(
                f"   \u274c Non-integer component ID in '{context}'\n"
                f"      \u251c\u2500 Received: {comp_id} (type: {type(comp_id).__name__})\n"
                f"      \u251c\u2500 Error: {e}\n"
                f"      \u2514\u2500 LLM must return integer IDs only"
            )
            failed += 1
            continue
        if idx in id_to_fqdn:
            resolved.append(id_to_fqdn[idx])
            normalized += 1
            logger.debug(f"   \u2705 ID {idx} \u2192 {id_to_fqdn[idx]}")
        else:
            logger.warning(
                f"   \u274c Invalid ID {idx} in '{context}'\n"
                f"      \u251c\u2500 Valid range: 0-{max_id}\n"
                f"      \u2514\u2500 LLM returned out-of-range ID"
            )
            failed += 1

    # A component named twice (by its number and by a name form) is listed once, in first-named order.
    resolved = list(dict.fromkeys(resolved))
    return resolved, normalized, failed


def normalize_component_ids_by_lookup(
    module_tree: Dict,
    id_to_fqdn: Dict[int, str]
) -> Dict:
    """
    Replace component IDs with FQDNs using direct lookup.
    This is the CLEAN replacement for 200+ lines of fuzzy matching.

    Args:
        module_tree: LLM clustering response with component IDs
        id_to_fqdn: Mapping from integer ID to FQDN

    Returns:
        Module tree with IDs replaced by FQDNs
    """
    logger.info("\U0001f504 Normalizing component IDs via direct lookup")

    total_normalized = 0
    total_failed = 0

    for module_name, module_data in module_tree.items():
        resolved, normalized, failed = normalize_component_id_list(
            module_data.get('components', []),
            id_to_fqdn,
            context=f"module '{module_name}'",
        )
        module_data['components'] = resolved
        total_normalized += normalized
        total_failed += failed

    logger.info(f"   \u2705 Normalized {total_normalized} component IDs")
    if total_failed > 0:
        logger.warning(f"   \u26a0\ufe0f  Failed to normalize {total_failed} IDs")

    return module_tree


# How many left-out components one placement call names, so its prompt stays small whatever the repository's size.
PLACEMENT_BATCH_SIZE = 400


def _component_dir(fqdn: str, components: Dict[str, Node]) -> List[str]:
    """The directory a component's file is in, as path segments."""
    node = components.get(fqdn)
    path = getattr(node, 'relative_path', None) or fqdn.split('::')[0]
    return [part for part in path.replace('\\', '/').split('/')[:-1] if part]


def _shared_prefix(a: List[str], b: List[str]) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def place_by_path(module_tree: Dict[str, Any], left_out: List[str], components: Dict[str, Node]) -> Dict[str, List[str]]:
    """Each component goes to the module holding the component whose directory shares the longest path with its own.

    A tie goes to the larger module, then to the module named first. Deterministic and free: the net under the model's
    placement, so no component is ever left without a module.
    """
    module_dirs = {
        name: [_component_dir(fqdn, components) for fqdn in info.get('components', [])]
        for name, info in module_tree.items()
    }
    placed: Dict[str, List[str]] = defaultdict(list)
    for fqdn in left_out:
        own = _component_dir(fqdn, components)
        best = max(
            module_dirs,
            key=lambda name: (
                max((_shared_prefix(own, d) for d in module_dirs[name]), default=0),
                len(module_dirs[name]),
                -list(module_dirs).index(name),
            ),
        )
        placed[best].append(fqdn)
    return dict(placed)


def _ask_placement(
    module_tree: Dict[str, Any],
    left_out: List[str],
    components: Dict[str, Node],
    config: Config,
) -> Dict[str, List[str]]:
    """Ask the clustering model which existing module each left-out component belongs in."""
    import json

    modules = []
    for name, info in module_tree.items():
        members = info.get('components', [])
        sample = ', '.join(fqdn.split('::')[-1] for fqdn in members[:12])
        modules.append(f"- {name} (path: {info.get('path') or '-'}; {len(members)} components, e.g. {sample})")
    placed: Dict[str, List[str]] = defaultdict(list)
    for start in range(0, len(left_out), PLACEMENT_BATCH_SIZE):
        batch = left_out[start:start + PLACEMENT_BATCH_SIZE]
        lines = []
        for idx, fqdn in enumerate(batch):
            node = components.get(fqdn)
            lines.append(f"{idx}: {fqdn.split('::')[-1]} ({getattr(node, 'relative_path', None) or fqdn.split('::')[0]})")
        prompt = (
            "The components of a repository were grouped into these modules:\n"
            + "\n".join(modules)
            + "\n\nThese components were not placed in any module yet. Each one is an integer ID, its name and its file:\n"
            + "\n".join(lines)
            + "\n\nPlace EVERY component above in the one existing module it belongs to. Use only the module names listed."
            " Answer with a JSON object from module name to the list of bare integer IDs placed in it, wrapped in"
            " <PLACEMENTS> and </PLACEMENTS>, with nothing else."
        )
        try:
            response = call_llm(prompt, config, model=config.cluster_model)
            body = response.split('<PLACEMENTS>')[1].split('</PLACEMENTS>')[0]
            answer = json.loads(body)
        except Exception as e:  # a failed batch is placed by path below
            logger.warning(f"   ⚠️  Placement call failed for {len(batch)} components: {type(e).__name__}: {e}")
            continue
        if not isinstance(answer, dict):
            continue
        batch_ids = dict(enumerate(batch))
        taken = set()
        for name, ids in answer.items():
            if name not in module_tree:
                logger.warning(f"   \u274c Placement named module '{name}', which clustering did not create; its IDs are placed by path")
                continue
            if not isinstance(ids, list):
                logger.warning(f"   \u274c Placement for module '{name}' is not a list of IDs; placed by path")
                continue
            resolved, _, _ = normalize_component_id_list(ids, batch_ids, context=f"placement into '{name}'")
            for fqdn in resolved:
                if fqdn not in taken:
                    taken.add(fqdn)
                    placed[name].append(fqdn)
    return dict(placed)


# The share of a clustering answer's component ids that may fail to resolve before the answer is refused: past it the
# model ignored the integer-id format, under it the misses are dropped and their components placed by the left-out pass.
MAX_UNRESOLVED_ID_SHARE = 0.05


def place_left_out_components(
    module_tree: Dict[str, Any],
    leaf_nodes: List[str],
    components: Dict[str, Node],
    config: Config,
) -> int:
    """Put every leaf node the clustering left out into a module: the model's choice first, then by path.

    The documentation covers only the components a module holds, so a component no module holds is never documented
    (one repository's clustering placed 376 of its 1,077 components). Returns how many were placed.
    """
    held = {fqdn for info in module_tree.values() for fqdn in info.get('components', [])}
    left_out = [fqdn for fqdn in dict.fromkeys(leaf_nodes) if fqdn in components and fqdn not in held]
    if not left_out or not module_tree:
        return 0
    logger.info(f"🧩 {len(left_out)} of {len(left_out) + len(held)} components left out by clustering; placing them")
    by_model = _ask_placement(module_tree, left_out, components, config)
    for name, fqdns in by_model.items():
        module_tree[name].setdefault('components', []).extend(fqdns)
    model_placed = {fqdn for fqdns in by_model.values() for fqdn in fqdns}
    rest = [fqdn for fqdn in left_out if fqdn not in model_placed]
    by_path = place_by_path(module_tree, rest, components) if rest else {}
    for name, fqdns in by_path.items():
        module_tree[name].setdefault('components', []).extend(fqdns)
    logger.info(f"   └─ placed {len(model_placed)} by the model and {len(rest)} by file path")
    return len(left_out)


# Rounds a cut-off clustering answer is continued for: each round clusters only the components no module holds yet.
MAX_CLUSTER_CONTINUATIONS = 6


def parse_grouped_components(response: str) -> tuple[Optional[Dict[str, Any]], bool]:
    """The modules of a clustering answer, and whether the answer was cut off.

    A complete answer is one JSON object between <GROUPED_COMPONENTS> tags. An answer the output cap cut off (a
    repository of 14,249 components: the ids alone outrun 32,000 output tokens) has no closing tag and no closing
    brace; every module written out whole before the cut is kept, the one being written is dropped. None when the
    answer holds no module at all.
    """
    import json
    if "<GROUPED_COMPONENTS>" not in response:
        return None, False
    body = response.split("<GROUPED_COMPONENTS>", 1)[1]
    cut = "</GROUPED_COMPONENTS>" not in body
    body = body.split("</GROUPED_COMPONENTS>", 1)[0].strip()
    if not cut:
        try:
            tree = json.loads(body)
            return (tree if isinstance(tree, dict) else None), False
        except json.JSONDecodeError:
            pass  # read entry by entry below, like a cut answer
    decoder = json.JSONDecoder()
    tree: Dict[str, Any] = {}
    pos = body.find("{")
    if pos < 0:
        return None, cut
    pos += 1
    while True:
        while pos < len(body) and body[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(body) or body[pos] == "}":
            break
        try:
            key, pos = decoder.raw_decode(body, pos)
            while pos < len(body) and body[pos] in " \t\r\n":
                pos += 1
            if pos >= len(body) or body[pos] != ":":
                break
            pos += 1
            while pos < len(body) and body[pos] in " \t\r\n":
                pos += 1
            value, pos = decoder.raw_decode(body, pos)
        except (json.JSONDecodeError, ValueError):
            cut = True
            break
        if isinstance(key, str) and isinstance(value, dict):
            tree[key] = value
    return (tree or None), cut


def _cluster_answer(leaf_nodes: List[str], components: Dict[str, Node], config: Config,
                    current_module_tree: dict, current_module_name: Optional[str],
                    held_names: Optional[List[str]] = None) -> tuple[Dict[str, Any], bool]:
    """ONE clustering call over `leaf_nodes`: its modules (component ids resolved to names) and whether it was cut off.
    `held_names` are modules an earlier, cut-off answer already created: the prompt asks for new modules only."""
    potential_core_components, _with_code, id_to_fqdn, _descriptions = format_potential_core_components(leaf_nodes, components)
    prompt = format_cluster_prompt(potential_core_components, current_module_tree, current_module_name)
    if held_names:
        prompt += (
            "\n\nThese modules already exist and hold the repository's other components: "
            + ", ".join(held_names)
            + ". Group the components listed above into NEW modules with names not in that list."
        )
    logger.info(f"🤖 Calling clustering LLM ({len(leaf_nodes)} components, model {config.cluster_model})")
    response = call_llm(prompt, config, model=config.cluster_model)
    logger.info(f"   ✅ Clustering LLM response received ({len(response)} chars)")
    tree, cut = parse_grouped_components(response)
    if tree is None:
        logger.error(f"Invalid LLM response format - no module in the answer: {response[:200]}...")
        return {}, cut
    ids_before = sum(len(m.get('components', [])) for m in tree.values() if isinstance(m, dict))
    tree = normalize_component_ids_by_lookup(tree, id_to_fqdn)
    ids_after = sum(len(m.get('components', [])) for m in tree.values())
    unresolved = ids_before - ids_after
    if unresolved > 0:
        if ids_before == 0 or unresolved / ids_before > MAX_UNRESOLVED_ID_SHARE:
            logger.error(
                f"\u274c Clustering aborted: {unresolved} of {ids_before} component "
                f"ID(s) could not be resolved to an FQDN (valid range 0-{len(id_to_fqdn) - 1}).\n"
                f"   \u2514\u2500 The LLM ignored the integer-ID instruction; see the warnings above."
            )
            return {}, cut
        emptied = [name for name, info in tree.items() if not info.get('components')]
        for name in emptied:
            del tree[name]
        logger.warning(
            f"\u26a0\ufe0f  {unresolved} of {ids_before} component ID(s) could not be resolved and were dropped"
            + (f"; {len(emptied)} module(s) left empty were removed" if emptied else "")
            + "; the components they stood for are placed below."
        )
    if cut:
        logger.warning(f"⚠️  The clustering answer was cut off; kept the {len(tree)} module(s) written out whole")
    return tree, cut


def cluster_modules(
    leaf_nodes: List[str],
    components: Dict[str, Node],
    config: Config,
    current_module_tree: dict[str, Any] = {},
    current_module_name: str = None,
    current_module_path: List[str] = []
) -> Dict[str, Any]:
    """
    Cluster the potential core components into modules.
    """
    logger.info("🗂️  Module Clustering Operation")
    logger.info(f"   ├─ Current module: {current_module_name or '(repository level)'}")
    logger.info(f"   ├─ Module path: {' > '.join(current_module_path) if current_module_path else '(root)'}")
    logger.info(f"   ├─ Leaf nodes to cluster: {len(leaf_nodes)}")
    logger.info(f"   └─ Components dictionary size: {len(components)} components")
    logger.info("")

    # ✅ Pre-flight validation - check all leaf nodes exist in components
    if not validate_components_before_clustering(components, leaf_nodes):
        logger.warning("⚠️  Pre-flight validation found issues, filtering out missing components...")
        # Filter out missing components
        valid_leaf_nodes = [ln for ln in leaf_nodes if ln in components]
        logger.warning(f"   Filtered from {len(leaf_nodes)} to {len(valid_leaf_nodes)} valid leaf nodes")
        leaf_nodes = valid_leaf_nodes

        if not leaf_nodes:
            logger.error("❌ No valid leaf nodes remaining after filtering")
            return {}

    # Get ID-based component formatting
    potential_core_components, potential_core_components_with_code, id_to_fqdn, id_descriptions = \
        format_potential_core_components(leaf_nodes, components)

    token_count = count_tokens(potential_core_components_with_code)
    logger.info(f"   ├─ Potential components (with code): {token_count} tokens")
    logger.info(f"   ├─ Max token per module: {config.max_token_per_module}")
    logger.info(f"   └─ ID-based system: {len(id_to_fqdn)} components mapped")

    # Only skip clustering for RECURSIVE sub-module calls (current_module_name is set):
    # a sub-module that already fits under the threshold must not be split further.
    # At the TOP level (current_module_name is None) we must ALWAYS cluster — otherwise
    # a repo whose components fit under max_token_per_module returns an empty module tree,
    # and the caller falls back to arbitrary synthetic `module_1/module_2/...` buckets
    # instead of real, semantically-named modules.
    if current_module_name is not None and token_count <= config.max_token_per_module:
        logger.info(f"   └─ ⏭️  Skipping clustering - sub-module fits in single unit ({token_count} ≤ {config.max_token_per_module})")
        return {}

    logger.info(f"   └─ ✅ Proceeding with clustering - components exceed threshold")
    logger.info("")

    module_tree, cut = _cluster_answer(leaf_nodes, components, config, current_module_tree, current_module_name)
    # A cut-off answer is continued, never thrown away: the components no module holds yet are clustered again, into
    # new modules, until every one is held or a round adds nothing. A cut answer used to empty the tree, and the
    # synthetic fallback (5 files per module, 1,787 modules side by side) then made every page's context and the
    # repository overview too large for any model (openframe-oss-frontend, 2026-12-03).
    rounds = 0
    while cut and module_tree and rounds < MAX_CLUSTER_CONTINUATIONS:
        rounds += 1
        held = {fqdn for info in module_tree.values() for fqdn in info.get('components', [])}
        rest = [fqdn for fqdn in dict.fromkeys(leaf_nodes) if fqdn in components and fqdn not in held]
        if not rest:
            break
        logger.info(f"🔁 Continuing clustering (round {rounds}): {len(rest)} of {len(leaf_nodes)} components are in no module yet")
        more, cut = _cluster_answer(rest, components, config, current_module_tree, current_module_name, held_names=list(module_tree))
        added = 0
        for name, info in more.items():
            unique = name
            n = 2
            while unique in module_tree:
                unique = f"{name}_{n}"
                n += 1
            module_tree[unique] = info
            added += 1
        if not added:
            break

    # check if the module tree is valid
    if len(module_tree) <= 1:
        logger.debug(f"Skipping clustering for {current_module_name} because the module tree is too small: {len(module_tree)} modules")
        return {}

    place_left_out_components(module_tree, leaf_nodes, components, config)

    if current_module_tree == {}:
        current_module_tree = module_tree
    else:
        value = current_module_tree
        for key in current_module_path:
            # Ensure the key exists and has a children dict
            if key not in value:
                logger.warning(f"Module '{key}' not found in tree during clustering")
                value[key] = {"children": {}}
            if "children" not in value[key]:
                logger.warning(f"Module '{key}' missing 'children' key during clustering")
                value[key]["children"] = {}
            value = value[key]["children"]
        for module_name, module_info in module_tree.items():
            del module_info["path"]
            value[module_name] = module_info

    for module_name, module_info in module_tree.items():
        sub_leaf_nodes = module_info.get("components", [])

        # Filter sub_leaf_nodes to ensure they exist in components
        valid_sub_leaf_nodes = []
        sub_skipped = 0
        for node in sub_leaf_nodes:
            if node in components:
                valid_sub_leaf_nodes.append(node)
            else:
                sub_skipped += 1
                # Extract namespace from FQDN
                namespace = ""
                is_deps = False
                if '.' in node:
                    namespace = node.split('.')[0]
                    is_deps = namespace.startswith('deps/')

                # Show available FQDNs for debugging
                possible_matches = [fqdn for fqdn in components.keys() if node in fqdn][:3]

                logger.warning(
                    f"Skipping invalid sub leaf node '{node}' in module '{module_name}'\n"
                    f"   ├─ FQDN format: {node}\n"
                    f"   ├─ Namespace: {namespace or '(unknown)'}\n"
                    f"   ├─ Source: {'dependency repo' if is_deps else 'main repo'}\n"
                    f"   ├─ Possible matches in components: {possible_matches if possible_matches else 'None'}\n"
                    f"   └─ Reason: Component not found after ID normalization\n"
                    f"   └─ This should not happen with ID-based system - possible LLM error"
                )

        if sub_skipped > 0:
            logger.info(f"📊 Sub-module '{module_name}': {len(valid_sub_leaf_nodes)} valid nodes, {sub_skipped} skipped")

        current_module_path.append(module_name)
        module_info["children"] = {}
        module_info["children"] = cluster_modules(valid_sub_leaf_nodes, components, config, current_module_tree, module_name, current_module_path)
        current_module_path.pop()

    return module_tree


# ============================================================================
# BACKWARD COMPATIBILITY LAYER
# ============================================================================
# These functions are deprecated but kept for compatibility with existing code
# that imports them (e.g., agent_tools/generate_sub_module_documentations.py)

def build_short_id_to_fqdn_map(components: Dict[str, Any]) -> Dict[str, str]:
    """
    DEPRECATED: This function is no longer used in ID-based clustering.
    Kept for backward compatibility with agent_tools module.

    The new ID-based system uses integer IDs (0, 1, 2...) instead of short IDs.
    This function returns an empty dict as the normalization logic in
    generate_sub_module_documentations.py now uses direct FQDN matching.

    Args:
        components: Dictionary of components (unused)

    Returns:
        Empty dict - normalization now uses direct FQDN lookup

    MIGRATION GUIDE:
        Old approach (short ID):
            short_to_fqdn = build_short_id_to_fqdn_map(components)
            if comp_id in short_to_fqdn:
                fqdn = short_to_fqdn[comp_id]

        New approach (direct FQDN):
            if comp_id in components:  # Direct lookup
                use comp_id as FQDN
    """
    import warnings
    warnings.warn(
        "build_short_id_to_fqdn_map() is deprecated in ID-based clustering. "
        "Use direct FQDN lookup: 'if comp_id in components' instead. "
        "This function will be removed in v2.0.",
        DeprecationWarning,
        stacklevel=2
    )

    # Return empty dict - the calling code has fallback logic
    # Lines 43-44 in generate_sub_module_documentations.py:
    # if comp_id in deps.components:  # This handles direct FQDN lookup
    return {}


def _find_best_path_match(llm_id: str, candidates: List[str]) -> Optional[str]:
    """
    DEPRECATED: This function is no longer used in ID-based clustering.
    Kept for backward compatibility.

    The new ID-based system eliminates the need for fuzzy path matching
    by using integer IDs and direct FQDN resolution.

    Returns:
        None - indicates no match found
    """
    import warnings
    warnings.warn(
        "_find_best_path_match() is deprecated in ID-based clustering. "
        "This function will be removed in v2.0.",
        DeprecationWarning,
        stacklevel=2
    )
    return None
