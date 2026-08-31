"""Composition root for FastAPI.

The only place production repository/executor singletons get wired
together for the API layer. Tests never import this module - they build
their own fakes and construct `MissionRuntime` directly (see
backend/tests/fakes.py), so nothing here needs to be mockable.
"""

from __future__ import annotations

from functools import lru_cache

from .repositories.household_repository import get_household_repository
from .repositories.mission_repository import get_mission_repository
from .runtime.agent_executor import AdkAgentExecutor, AgentExecutor
from .runtime.mission_runtime import MissionRuntime


@lru_cache(maxsize=1)
def get_agent_executor() -> AgentExecutor:
    # Deferred import of google.adk happens inside AdkAgentExecutor itself -
    # constructing it is the first point this process actually needs ADK.
    return AdkAgentExecutor()


@lru_cache(maxsize=1)
def get_mission_runtime() -> MissionRuntime:
    return MissionRuntime(
        agent_executor=get_agent_executor(),
        mission_repository=get_mission_repository(),
        household_repository=get_household_repository(),
    )
