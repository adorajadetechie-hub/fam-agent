"""Abstraction around actually invoking the ADK agent for one reasoning
cycle.

This exists so the deterministic mission runtime can be unit tested (see
backend/tests/fakes.py) without a live ADK/Gemini call, and so the
`google.adk`/`google.genai` imports stay out of any module that doesn't
actually run an agent turn - they're deferred into `AdkAgentExecutor`
itself, not imported at module load time.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class AgentCycleResult:
    decision: dict = field(default_factory=dict)
    tool_calls: list[str] = field(default_factory=list)


class AgentExecutor(ABC):
    @abstractmethod
    async def run_cycle(
        self, *, user_id: str, session_id: str, household_id: str, prompt: str, is_retry: bool = False
    ) -> AgentCycleResult:
        """Run one Gemini reasoning turn.

        `is_retry` marks a bounded, Python-initiated follow-up call (see
        `app.runtime.mission_runtime`'s consistency check) rather than a
        new reasoning cycle in the mission's own loop - real
        implementations may ignore it functionally, but test fakes use it
        to keep a scripted retry from being mistaken for the next real
        cycle."""
        ...


class AdkAgentExecutor(AgentExecutor):
    """Real implementation - wraps the single Fam Agent `LlmAgent` behind
    ADK's `Runner` + `InMemorySessionService`.

    Session state carries only the plain `household_id` - tools resolve
    their own repository singletons directly (see app/tools/*.py), so this
    stays compatible with any SessionService implementation.
    """

    def __init__(self, agent=None, session_service=None) -> None:
        from google.adk.runners import Runner
        from google.adk.sessions import InMemorySessionService

        from ..agent import fam_agent
        from ..config import settings

        self._session_service = session_service or InMemorySessionService()
        self._runner = Runner(
            agent=agent or fam_agent, app_name=settings.app_name, session_service=self._session_service
        )
        self._app_name = settings.app_name

    async def run_cycle(
        self, *, user_id: str, session_id: str, household_id: str, prompt: str, is_retry: bool = False
    ) -> AgentCycleResult:
        from google.genai import types as genai_types

        await self._session_service.create_session(
            app_name=self._app_name,
            user_id=user_id,
            session_id=session_id,
            state={"household_id": household_id},
        )
        user_message = genai_types.Content(role="user", parts=[genai_types.Part(text=prompt)])

        tool_calls: list[str] = []
        async for event in self._runner.run_async(
            user_id=user_id, session_id=session_id, new_message=user_message
        ):
            for part in getattr(getattr(event, "content", None), "parts", None) or []:
                function_call = getattr(part, "function_call", None)
                if function_call is not None:
                    tool_calls.append(getattr(function_call, "name", "unknown_tool"))

        session = await self._session_service.get_session(
            app_name=self._app_name, user_id=user_id, session_id=session_id
        )
        decision = (session.state.get("mission_plan_decision") if session else None) or {}
        return AgentCycleResult(decision=decision, tool_calls=tool_calls)
