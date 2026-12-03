"""Agent orchestration for documentation generation.

This module defines AgentOrchestrator, the component responsible for
creating and running pydantic_ai agents that generate documentation for
modules discovered in a repository. It selects agent configurations based
on module complexity, wires up the required tools and dependencies, and
drives the per-module documentation generation pipeline (loading/saving the
module tree, invoking the agent, and persisting generated docs).
"""

from pydantic_ai import Agent
from pydantic_ai.exceptions import (
    FallbackExceptionGroup,
    ModelConnectionError,
    ModelRateLimitError,
    ModelRequestTimeout,
    ModelServerError,
    ModelUnavailableError,
)
from pydantic_ai.usage import UsageLimits
import asyncio
import copy
from codewiki.src.be.usage_tracker import run_and_record
# import logfire
import logging
import os
import traceback
from typing import Dict, List, Any

# Configure logging and monitoring

logger = logging.getLogger(__name__)

# A module whose agent run fails on a passing provider problem (a dropped connection, a rate limit, an outage) is
# run again, after the SDK's own retries are spent: these waits outlast a short outage or a laptop's network coming
# back. Any other error fails the module at once.
MODULE_RUN_RETRY_DELAYS_S = (60, 300)
_TRANSIENT_MODEL_ERRORS = (
    ModelConnectionError,
    ModelRateLimitError,
    ModelRequestTimeout,
    ModelServerError,
    ModelUnavailableError,
)


def is_transient_model_error(error: BaseException) -> bool:
    """Whether a failed agent run may succeed when run again: every model it tried failed on a passing problem."""
    if isinstance(error, FallbackExceptionGroup):
        return all(is_transient_model_error(child) for child in error.exceptions)
    return isinstance(error, _TRANSIENT_MODEL_ERRORS)

# try:
#     # Configure logfire with environment variables for Docker compatibility
#     logfire_token = os.getenv('LOGFIRE_TOKEN')
#     logfire_project = os.getenv('LOGFIRE_PROJECT_NAME', 'default')
#     logfire_service = os.getenv('LOGFIRE_SERVICE_NAME', 'default')
    
#     if logfire_token:
#         # Configure with explicit token (for Docker)
#         logfire.configure(
#             token=logfire_token,
#             project_name=logfire_project,
#             service_name=logfire_service,
#         )
#     else:
#         # Use default configuration (for local development with logfire auth)
#         logfire.configure(
#             project_name=logfire_project,
#             service_name=logfire_service,
#         )
    
#     logfire.instrument_pydantic_ai()
#     logger.debug(f"Logfire configured successfully for project: {logfire_project}")
    
# except Exception as e:
#     logger.warning(f"Failed to configure logfire: {e}")

# Local imports
from codewiki.src.be.agent_tools.deps import CodeWikiDeps
from codewiki.src.be.agent_tools.read_code_components import read_code_components_tool
from codewiki.src.be.agent_tools.str_replace_editor import str_replace_editor_tool
from codewiki.src.be.agent_tools.code_graph import code_graph_tools
from codewiki.src.be.agent_tools.generate_sub_module_documentations import generate_sub_module_documentation_tool
from codewiki.src.be.llm_services import create_fallback_models, reset_request_counter
from codewiki.src.be.prompt_template import (
    format_user_prompt,
    format_system_prompt,
    format_leaf_system_prompt,
)
from codewiki.src.be.utils import is_complex_module
from codewiki.src.config import (
    Config,
    MODULE_TREE_FILENAME,
    OVERVIEW_FILENAME,
)
from codewiki.src.utils import file_manager
from codewiki.src.be.dependency_analyzer.models.core import Node



_TREE_LOCKS: Dict[int, asyncio.Lock] = {}


def _tree_lock() -> asyncio.Lock:
    """One lock per event loop around reading and writing module_tree.json."""
    loop = asyncio.get_running_loop()
    return _TREE_LOCKS.setdefault(id(loop), asyncio.Lock())


def graft_module(target: Dict[str, Any], source: Dict[str, Any], module_path: List[str]) -> None:
    """Put the module at `module_path` in `source` into `target`, leaving every other module of `target` as it is. An
    empty path (the whole repository documented as one page) copies the tree whole."""
    if not module_path:
        target.clear()
        target.update(source)
        return
    src: Any = source
    dst: Any = target
    for part in module_path[:-1]:
        src = src[part].setdefault("children", {})
        dst = dst.setdefault(part, {}).setdefault("children", {})
    dst[module_path[-1]] = src[module_path[-1]]


class AgentOrchestrator:
    """Orchestrates the AI agents for documentation generation."""

    def __init__(self, config: Config):
        self.config = config
        self.fallback_models = create_fallback_models(config)
        self.custom_instructions = config.get_prompt_addition() if config else None

        # Log custom instructions status for debugging
        if self.custom_instructions:
            logger.info("🔧 AgentOrchestrator initialized with custom instructions")
            logger.info(f"   ├─ Combined instructions length: {len(self.custom_instructions)} chars")
            logger.info(f"   └─ Preview: {self.custom_instructions[:100]}...")
        else:
            logger.info("🔧 AgentOrchestrator initialized without custom instructions")
    
    def create_agent(self, module_name: str, components: Dict[str, Any],
                    core_component_ids: List[str]) -> Agent:
        """Create an appropriate agent based on module complexity."""
        # FLAMINGO_PATCH: Added retries=3 to fix "Tool exceeded max retries count of 1" errors
        if is_complex_module(components, core_component_ids):
            return Agent(
                self.fallback_models,
                name=module_name,
                deps_type=CodeWikiDeps,
                tools=[
                    read_code_components_tool,
                    str_replace_editor_tool,
                    generate_sub_module_documentation_tool,
                    *code_graph_tools(),
                ],
                system_prompt=format_system_prompt(module_name, self.custom_instructions),
                retries=3,  # From fork
            )
        else:
            return Agent(
                self.fallback_models,
                name=module_name,
                deps_type=CodeWikiDeps,
                tools=[read_code_components_tool, str_replace_editor_tool, *code_graph_tools()],
                system_prompt=format_leaf_system_prompt(module_name, self.custom_instructions),
                retries=3,  # From fork
            )
    
    async def process_module(self, module_name: str, components: Dict[str, Node],
                           core_component_ids: List[str], module_path: List[str], working_dir: str) -> Dict[str, Any]:
        """Process a single module and generate its documentation."""
        logger.info(f"📝 Processing module: {module_name}")
        logger.info(f"   └─ Core components: {len(core_component_ids)}")
        logger.info(f"   └─ Module path: {' > '.join(module_path) if module_path else '(root)'}")
        logger.info(f"   └─ Working directory: {working_dir}")

        # Reset request counter for this module
        reset_request_counter(module_name)

        # Load or create module tree
        # CRITICAL: module_tree.json is ALWAYS in the BASE docs directory,
        # not in the module's subdirectory (working_dir may be a nested path)
        base_docs_dir = os.path.abspath(self.config.docs_dir)
        module_tree_path = os.path.join(base_docs_dir, MODULE_TREE_FILENAME)
        module_tree = file_manager.load_json(module_tree_path)
        
        # Create agent
        is_complex = is_complex_module(components, core_component_ids)
        agent_type = "Complex (with sub-modules)" if is_complex else "Leaf (single module)"
        logger.info(f"   └─ Agent type: {agent_type}")
        agent = self.create_agent(module_name, components, core_component_ids)

        # Create dependencies
        deps = CodeWikiDeps(
            absolute_docs_path=working_dir,
            absolute_repo_path=str(os.path.abspath(self.config.repo_path)),
            registry={},
            components=components,
            path_to_current_module=module_path,
            current_module_name=module_name,
            module_tree=module_tree,
            max_depth=self.config.max_depth,
            current_depth=1,
            config=self.config,
            custom_instructions=self.custom_instructions
        )

        # check if overview docs already exists
        overview_docs_path = os.path.join(working_dir, OVERVIEW_FILENAME)
        if os.path.exists(overview_docs_path):
            logger.info(f"✓ Overview docs already exists at {overview_docs_path}")
            return module_tree

        # check if module docs already exists
        # HIERARCHICAL OUTPUT: working_dir already includes module name from _get_nested_working_dir()
        # e.g., working_dir = "docs/architecture/api_service_core"
        # File should be at: "docs/architecture/api_service_core/api_service_core.md"
        docs_path = os.path.join(working_dir, f"{module_name}.md")
        if os.path.exists(docs_path):
            logger.info(f"✓ Module docs already exists at {docs_path}")
            return module_tree
        
        # Run agent
        # FLAMINGO_PATCH: Added usage_limits to prevent "request_limit of 50" exceeded errors
        logger.info(f"   └─ Starting agent execution...")
        logger.info(f"   └─ Usage limits: 1000 requests max")
        logger.info("")

        # Format and log the user prompt
        user_prompt = format_user_prompt(
            module_name=module_name,
            core_component_ids=core_component_ids,
            components=components,
            module_tree=deps.module_tree
        )
        logger.info(f"📨 Agent Execution - User Prompt Ready")
        logger.info(f"   ├─ Module: {module_name}")
        logger.info(f"   ├─ Agent type: {agent_type}")
        logger.info(f"   ├─ User prompt length: {len(user_prompt)} chars (~{len(user_prompt) // 4} tokens)")
        logger.info(f"   └─ 🚀 Invoking agent with formatted prompts...")
        logger.info("")

        try:
            # A retry starts from the state the first attempt started with. Sub-modules a failed attempt finished stay
            # finished (deps.finished_sub_modules), so they are neither written nor paid for twice.
            start_state = (copy.deepcopy(deps.module_tree), list(deps.path_to_current_module), deps.current_module_name, deps.current_depth)
            for attempt, delay in enumerate((*MODULE_RUN_RETRY_DELAYS_S, None), start=1):
                if attempt > 1:
                    deps.module_tree = copy.deepcopy(start_state[0])
                    deps.path_to_current_module[:] = start_state[1]
                    deps.current_module_name, deps.current_depth = start_state[2], start_state[3]
                try:
                    result = await run_and_record(
                        agent,
                        module_name,
                        user_prompt,
                        deps=deps,
                        usage_limits=UsageLimits(request_limit=1000),
                    )
                    break
                except Exception as run_error:
                    if delay is None or not is_transient_model_error(run_error):
                        raise
                    logger.warning(
                        f"⏳ {module_name}: attempt {attempt} failed on a passing provider error "
                        f"({type(run_error).__name__}: {run_error}); running it again in {delay}s"
                    )
                    await asyncio.sleep(delay)

            # Save updated module tree. Pages are written several at a time, so the file is re-read under a lock and
            # only this module's part of the tree is put back: saving deps.module_tree whole would erase the
            # sub-modules another page added since this one started.
            async with _tree_lock():
                latest = file_manager.load_json(module_tree_path)
                graft_module(latest, deps.module_tree, module_path)
                file_manager.save_json(latest, module_tree_path)
            logger.info(f"✅ Successfully generated documentation for: {module_name}")
            logger.info(f"   └─ Output: {docs_path}")

            # CRITICAL: Verify file was actually created
            if os.path.exists(docs_path):
                logger.info(f"   └─ ✓ File verified: {docs_path}")
            else:
                logger.error(f"   └─ ✗ FILE NOT FOUND: {docs_path}")
                logger.error(f"   └─ Agent completed but file doesn't exist!")
                # List what files DO exist in working_dir
                if os.path.exists(working_dir):
                    files_in_dir = os.listdir(working_dir)
                    logger.error(f"   └─ Files in {working_dir}: {files_in_dir}")
                else:
                    logger.error(f"   └─ Working directory doesn't exist: {working_dir}")

            return latest

        except Exception as e:
            logger.error(f"❌ Error processing module {module_name}: {str(e)}")
            logger.error(f"   └─ Traceback: {traceback.format_exc()}")
            raise
