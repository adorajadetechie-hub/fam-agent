"""The Fam Agent mission runtime.

This is the deterministic Python half of the architecture: persistence,
lifecycle validation, loop limits, and idempotency live here. All judgment
- what's missing, what tool to call, whether an observation matters,
whether to replan, what the revised plan should say - belongs to Gemini via
the single ADK `LlmAgent` (see `app.agent`), reached only through the
`AgentExecutor` abstraction (`app.runtime.agent_executor`). This class never
fabricates a plan itself; it only reads back whatever `propose_mission_plan`
recorded via the executor and persists it. Deliberately has no import of
`google.adk`/`google.genai` at all - that keeps this module (and its tests)
independent of whether those packages are installed.

Loop (product spec item 19), implemented across `create_mission` /
`submit_answer` / `ingest_observation` / `approve` (the four ways a mission
can be nudged) and the shared `_run_until_paused` / `_run_cycle` internals:
load mission -> retrieve household -> invoke Gemini (which itself calls
whichever tools it needs) -> validate its propose_mission_plan decision
against the contract in `app.runtime.agent_decision` -> update + persist
mission -> continue immediately while still within a bounded number of
cycles, otherwise pause and wait for the next event. A cycle that didn't
honor the contract (no call, more than one call, or a malformed decision)
fails the mission outright rather than guessing at what the agent meant.
"""

from __future__ import annotations

import re
import uuid

from ..models._timestamps import utcnow
from ..models.events import MissionEvent, MissionEventType
from ..models.mission import (
    CompletionResult,
    ItemStatus,
    Mission,
    MissionAction,
    MissionState,
    Observation,
    ReplanEvent,
)
from ..repositories.household_repository import HouseholdRepository
from ..repositories.mission_repository import MissionNotFoundError, MissionRepository
from ..tools.weather import get_weather_forecast
from .agent_decision import AgentContractViolation, AgentDecision, validate_agent_decision
from .agent_executor import AgentExecutor
from .lifecycle import PAUSE_STATES, assert_valid_transition

MAX_CYCLES_PER_INVOCATION = 5
MAX_TOTAL_CYCLES = 25


class HouseholdNotFoundForMissionError(LookupError):
    pass


# Currency/duration "does the goal look like it states this" hints, used
# only to decide whether to ask Gemini to re-confirm a field it left empty
# (see `MissionRuntime._consistency_gaps`) - never to compute the actual
# value. Deliberately narrow (currency symbols/codes and the word "budget"
# for money; explicit day/weekday/relative-timeframe words for duration)
# so ordinary goal text doesn't trigger a needless follow-up call.
_CURRENCY_HINT = re.compile(r"[₹$€£]|\brs\.?\b|\binr\b|\busd\b|\bbudget\b", re.IGNORECASE)
_DURATION_HINT = re.compile(
    r"\b(today|tomorrow|tonight|this week|this month|next week|next month|"
    r"weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
    r"\d+\s*(day|days|week|weeks|month|months))\b",
    re.IGNORECASE,
)


class MissionRuntime:
    def __init__(
        self,
        agent_executor: AgentExecutor,
        mission_repository: MissionRepository,
        household_repository: HouseholdRepository,
    ) -> None:
        self._agent_executor = agent_executor
        self._mission_repository = mission_repository
        self._household_repository = household_repository

    # ------------------------------------------------------------------ #
    # Entry points - the only ways a mission moves forward
    # ------------------------------------------------------------------ #

    async def create_mission(self, household_id: str, goal: str) -> Mission:
        household = self._household_repository.get_household(household_id)
        if household is None:
            raise HouseholdNotFoundForMissionError(household_id)

        mission = Mission(
            id=str(uuid.uuid4()),
            household_id=household_id,
            original_goal=goal,
            location_context=self._location_context(household),
        )
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.MISSION_CREATED, f"Mission created: {goal!r}")

        mission = self._transition(mission, MissionState.UNDERSTANDING)
        self._mission_repository.save_mission(mission)
        return await self._run_until_paused(mission)

    async def submit_answer(self, mission_id: str, answer: str) -> Mission:
        mission = self._require_mission(mission_id)
        if mission.state != MissionState.WAITING_FOR_USER:
            raise ValueError(
                f"Mission {mission_id} is not waiting for a user answer (state={mission.state.value})."
            )
        mission.completed_actions.append(
            MissionAction(description=f"Household answered: {answer!r}", completed_at=utcnow())
        )
        mission.observations.append(Observation(kind="user_answer", description=answer, simulated=False))
        mission.pending_question = None
        mission = self._transition(mission, MissionState.UNDERSTANDING)
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.MISSION_RESUMED, "Resumed after household answer.")
        return await self._run_until_paused(mission)

    async def ingest_observation(
        self,
        mission_id: str,
        kind: str,
        description: str,
        simulated: bool = False,
        idempotency_key: str | None = None,
    ) -> Mission:
        mission = self._require_mission(mission_id)
        key = idempotency_key or f"{kind}:{description}"
        if any(o.idempotency_key == key for o in mission.observations):
            return mission  # duplicate event protection - already processed

        mission.observations.append(
            Observation(kind=kind, description=description, simulated=simulated, idempotency_key=key)
        )
        self._mission_repository.save_mission(mission)
        label = f"{kind}: {description}" + (" (simulated)" if simulated else "")
        self._log(mission.id, MissionEventType.EXTERNAL_OBSERVATION_RECEIVED, label)

        if mission.state not in (MissionState.MONITORING, MissionState.SHOPPING_ACTIVE):
            # Mission isn't in a resumable state yet - the observation is
            # recorded and will be picked up next time it does resume.
            return mission

        resume_state = mission.state  # MONITORING or SHOPPING_ACTIVE - where to return to after replanning
        mission = self._transition(mission, MissionState.REPLANNING)
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.REPLAN_REQUESTED, f"Replanning triggered by: {description}")
        self._log(mission.id, MissionEventType.MISSION_RESUMED, "Resumed to evaluate new observation.")
        return await self._run_until_paused(mission, resume_state=resume_state)

    async def approve(self, mission_id: str, approval_id: str) -> Mission:
        mission = self._require_mission(mission_id)
        match = next((a for a in mission.approval_requirements if a.id == approval_id), None)
        if match is None:
            raise ValueError(f"No approval requirement {approval_id} on mission {mission_id}.")
        match.approved = True
        match.approved_at = utcnow()

        if mission.state == MissionState.WAITING_FOR_APPROVAL and all(
            a.approved for a in mission.approval_requirements
        ):
            mission = self._transition(mission, MissionState.SCHEDULED)
            self._log(mission.id, MissionEventType.MISSION_RESUMED, "Resumed after approval.")
            self._mission_repository.save_mission(mission)
            return await self._run_until_paused(mission)

        self._mission_repository.save_mission(mission)
        return mission

    async def start_shopping(self, mission_id: str) -> Mission:
        """User-initiated: the household has started shopping. Purely
        mechanical - no agent invocation, no autonomous physical action;
        the user is telling Fam Agent what's actually happening."""
        mission = self._require_mission(mission_id)
        if mission.state != MissionState.MONITORING:
            raise ValueError(
                f"Mission {mission_id} is not ready to start shopping (state={mission.state.value})."
            )
        mission = self._transition(mission, MissionState.SHOPPING_ACTIVE)
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.SHOPPING_STARTED, "Shopping started.")
        return mission

    async def mark_item_status(self, mission_id: str, item_name: str, status: ItemStatus) -> Mission:
        """User-initiated: mark one required item completed/unavailable/
        skipped while shopping. An item marked unavailable is fed into the
        same generic observation/replanning mechanism every other
        disruption uses (product spec: "allow that observation to enter
        the same generic agent/replanning mechanism") - Python routes the
        event, Gemini decides whether it's worth replanning around."""
        mission = self._require_mission(mission_id)
        if mission.state != MissionState.SHOPPING_ACTIVE:
            raise ValueError(f"Mission {mission_id} is not currently shopping (state={mission.state.value}).")
        item = next((i for i in mission.required_items if i.name == item_name), None)
        if item is None:
            raise ValueError(f"No required item named {item_name!r} on mission {mission_id}.")
        item.status = status
        self._mission_repository.save_mission(mission)
        if status == ItemStatus.UNAVAILABLE:
            return await self.ingest_observation(
                mission_id,
                kind="product_unavailable",
                description=f"{item_name} is unavailable while shopping.",
            )
        return mission

    async def complete_mission(self, mission_id: str) -> Mission:
        """User-initiated: the household is done shopping. Aggregates real
        item statuses into a completion summary - factual counting of data
        the user already set, never a fabricated judgment - and does not
        require every item to be resolved (skipped/unavailable items are a
        normal outcome, not a block on completion)."""
        mission = self._require_mission(mission_id)
        if mission.state != MissionState.SHOPPING_ACTIVE:
            raise ValueError(f"Mission {mission_id} is not currently shopping (state={mission.state.value}).")

        fulfilled = [item.name for item in mission.required_items if item.status == ItemStatus.COMPLETED]
        unfulfilled = [item.name for item in mission.required_items if item.status != ItemStatus.COMPLETED]
        total = len(mission.required_items)
        if total:
            summary = f"Shopping complete: {len(fulfilled)} of {total} item(s) purchased."
            if unfulfilled:
                summary += f" Not purchased: {', '.join(unfulfilled)}."
        else:
            summary = "Shopping complete."

        mission.completion_result = CompletionResult(
            summary=summary, items_fulfilled=fulfilled, items_unfulfilled=unfulfilled
        )
        mission = self._transition(mission, MissionState.COMPLETED)
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.MISSION_COMPLETED, summary)
        return mission

    async def check_weather_for_active_missions(self) -> list[Mission]:
        """Scheduled/webhook adapter (product spec's "real event source"):
        checks the real weather provider for every mission currently in a
        resumable state and feeds the result in through the same external-
        event path a webhook or Pub/Sub push would use (`ingest_observation`).

        Never invents a forecast and never special-cases what a forecast
        should trigger (no "if rain, replan") - it only reports whatever
        `get_weather_forecast` actually returned; Gemini decides whether it
        matters enough to replan, same as any other observation. A mission
        whose location has no configured/working weather provider is
        skipped outright rather than fed a fabricated observation.
        """
        results = []
        for mission in self._mission_repository.list_active_missions():
            forecast = get_weather_forecast(mission.location_context)
            if forecast.get("status") != "ok":
                continue  # provider unavailable or failed - skip, never fabricate

            entries = forecast.get("forecast") or []
            if not entries:
                continue
            nearest = entries[0]
            description = (
                f"Weather forecast for {mission.location_context}: "
                f"{nearest.get('summary', 'n/a')}, {nearest.get('temperature_c', 'n/a')}°C, "
                f"{nearest.get('precipitation_probability', 'n/a')} precipitation probability "
                f"at {nearest.get('at', 'n/a')}."
            )
            # Keyed on the mission + the specific forecast entry, so a
            # repeated scheduled run with an unchanged forecast is a safe
            # no-op instead of a duplicate replan, but a genuinely new
            # forecast still gets through.
            idempotency_key = f"weather-check:{mission.id}:{nearest.get('at')}:{nearest.get('summary')}"
            updated = await self.ingest_observation(
                mission.id, kind="weather", description=description, idempotency_key=idempotency_key
            )
            results.append(updated)
        return results

    # ------------------------------------------------------------------ #
    # Internals
    # ------------------------------------------------------------------ #

    async def _run_until_paused(self, mission: Mission, resume_state: MissionState = MissionState.MONITORING) -> Mission:
        cycles_this_call = 0
        while mission.state not in PAUSE_STATES and cycles_this_call < MAX_CYCLES_PER_INVOCATION:
            if mission.cycle_count >= MAX_TOTAL_CYCLES:
                mission = self._fail_mission(
                    mission, "Exceeded the maximum number of reasoning cycles - stopped to avoid a runaway loop."
                )
                break
            mission = await self._run_cycle(mission, resume_state=resume_state)
            cycles_this_call += 1

        if mission.state in (
            MissionState.MONITORING,
            MissionState.SHOPPING_ACTIVE,
            MissionState.WAITING_FOR_USER,
            MissionState.WAITING_FOR_APPROVAL,
        ):
            self._log(mission.id, MissionEventType.MISSION_PAUSED, f"Paused in state {mission.state.value}.")
        return mission

    async def _run_cycle(self, mission: Mission, resume_state: MissionState = MissionState.MONITORING) -> Mission:
        household = self._household_repository.get_household(mission.household_id)
        if household is None:
            return self._fail_mission(mission, "Household no longer exists.")

        was_replanning = mission.state == MissionState.REPLANNING
        was_understanding = mission.state == MissionState.UNDERSTANDING
        session_id = f"{mission.id}-cycle-{mission.cycle_count}"
        prompt = self._build_prompt(mission)

        self._log(
            mission.id,
            MissionEventType.AGENT_INVOCATION_STARTED,
            f"Reasoning cycle {mission.cycle_count + 1} started.",
        )

        result = await self._agent_executor.run_cycle(
            user_id=household.owner_user_id,
            session_id=session_id,
            household_id=mission.household_id,
            prompt=prompt,
        )
        for tool_name in result.tool_calls:
            self._log(mission.id, MissionEventType.TOOL_CALLED, f"Called {tool_name}.")

        mission.cycle_count += 1

        try:
            decision = validate_agent_decision(result.tool_calls, result.decision)
        except AgentContractViolation as exc:
            return self._fail_mission(mission, f"Agent decision contract violated: {exc}")

        if was_understanding:
            gaps = self._consistency_gaps(mission, decision)
            if gaps:
                decision = await self._retry_for_consistency(mission, decision, gaps, household, session_id)

        mission = self._apply_decision(mission, decision, was_replanning, resume_state)
        mission.updated_at = utcnow()
        self._mission_repository.save_mission(mission)
        return mission

    def _consistency_gaps(self, mission: Mission, decision: AgentDecision) -> list[str]:
        """Flag - never derive values from - a mismatch between the
        mission's stated goal and this cycle's structured decision, so the
        runtime can ask Gemini to re-confirm rather than silently losing
        what it already reasoned about (product spec: "add validation so
        an internally inconsistent agent decision can be detected and
        handled appropriately"). Detection only: Python never computes or
        guesses the actual budget/duration value - see `_CURRENCY_HINT`/
        `_DURATION_HINT` above for exactly how narrow the check is."""
        if not decision.plan_summary:
            return []  # no plan committed yet (e.g. a clarifying question) - nothing to check
        goal = mission.original_goal
        gaps = []
        if decision.budget is None and _CURRENCY_HINT.search(goal):
            gaps.append("budget")
        if (not decision.duration or not decision.duration.strip()) and _DURATION_HINT.search(goal):
            gaps.append("duration")
        return gaps

    async def _retry_for_consistency(
        self, mission: Mission, decision: AgentDecision, gaps: list[str], household, session_id: str
    ) -> AgentDecision:
        """Bounded, Python-initiated follow-up: ask Gemini once to
        re-confirm the flagged field(s) against the original goal. This is
        a retry (Python's job), not a second semantic decision - Gemini can
        legitimately re-confirm there is genuinely no value, and Python
        only copies over whatever it says, never fabricates a number or
        timeframe itself. A retry that fails the decision contract, or
        doesn't resolve the gap, just leaves the original decision as-is."""
        prompt = self._build_retry_prompt(mission, gaps)
        result = await self._agent_executor.run_cycle(
            user_id=household.owner_user_id,
            session_id=f"{session_id}-consistency-retry",
            household_id=mission.household_id,
            prompt=prompt,
            is_retry=True,
        )
        for tool_name in result.tool_calls:
            self._log(mission.id, MissionEventType.TOOL_CALLED, f"Called {tool_name} (consistency check).")

        try:
            retry_decision = validate_agent_decision(result.tool_calls, result.decision)
        except AgentContractViolation:
            return decision

        resolved = []
        if "budget" in gaps and retry_decision.budget is not None:
            decision = decision.model_copy(
                update={
                    "budget": retry_decision.budget,
                    "currency": retry_decision.currency or decision.currency,
                }
            )
            resolved.append("budget")
        if "duration" in gaps and retry_decision.duration and retry_decision.duration.strip():
            decision = decision.model_copy(update={"duration": retry_decision.duration})
            resolved.append("duration")

        if resolved:
            self._log(
                mission.id,
                MissionEventType.MISSION_PLANNED,
                f"Confirmed {' and '.join(resolved)} after a follow-up check.",
            )
        return decision

    @staticmethod
    def _build_retry_prompt(mission: Mission, gaps: list[str]) -> str:
        return "\n".join(
            [
                f"Original goal: {mission.original_goal}",
                "Your last propose_mission_plan call left the following field(s) empty even though "
                "the goal appears to state them: " + ", ".join(gaps) + ".",
                "If the goal genuinely specifies a value for these fields, call propose_mission_plan "
                "again with them filled in. If it does not, call it again with the same empty value - "
                "do not guess.",
            ]
        )

    def _fail_mission(self, mission: Mission, reason: str) -> Mission:
        """Shared failure path for both loop-limit protection and a broken
        agent decision contract - always a clean transition to FAILED with a
        human-readable completion_result and a logged MISSION_FAILED event."""
        mission = self._transition(mission, MissionState.FAILED)
        mission.completion_result = CompletionResult(summary=reason)
        self._mission_repository.save_mission(mission)
        self._log(mission.id, MissionEventType.MISSION_FAILED, reason)
        return mission

    def _apply_decision(
        self,
        mission: Mission,
        decision: AgentDecision,
        was_replanning: bool,
        resume_state: MissionState = MissionState.MONITORING,
    ) -> Mission:
        """Decision has already passed `validate_agent_decision` - this only
        maps a trusted, typed decision onto the mission, it never re-validates."""
        if decision.interpreted_requirements:
            mission.interpreted_requirements = decision.interpreted_requirements
        if decision.plan_summary:
            mission.current_plan = decision.plan_summary
            mission.completed_actions.append(
                MissionAction(
                    description=decision.plan_summary, tool_name="propose_mission_plan", completed_at=utcnow()
                )
            )
        if decision.budget is not None:
            mission.budget = decision.budget
        if decision.currency and decision.currency.strip():
            mission.currency = decision.currency.strip().upper()
        if decision.duration and decision.duration.strip():
            mission.duration = decision.duration.strip()
        if decision.required_items:
            mission.required_items = decision.required_items
        if decision.family_constraints:
            mission.family_constraints = decision.family_constraints
        if decision.inventory_impact:
            mission.inventory_impact = decision.inventory_impact
        if decision.weather_decision is not None:
            mission.weather_decision = decision.weather_decision
        if decision.store_recommendations:
            mission.store_recommendations = decision.store_recommendations
        if decision.route_plan is not None:
            mission.route_plan = decision.route_plan
        if decision.shopping_window and decision.shopping_window.strip():
            mission.shopping_window = decision.shopping_window
        if decision.decision_summary and decision.decision_summary.strip():
            mission.decision_summary = decision.decision_summary

        if decision.clarifying_question:
            mission.pending_question = decision.clarifying_question
            mission = self._transition(mission, MissionState.WAITING_FOR_USER)
            self._log(
                mission.id, MissionEventType.MISSION_PLANNED, f"Waiting on household: {decision.clarifying_question}"
            )
            return mission

        if was_replanning:
            triggering = mission.observations[-1] if mission.observations else None
            replan_event = ReplanEvent(
                reason=triggering.description if triggering else "New information",
                summary=decision.plan_summary or "Plan re-evaluated - no material change needed.",
                triggering_observation_id=triggering.id if triggering else None,
            )
            mission.replanning_history.append(replan_event)
            mission = self._transition(mission, resume_state)
            self._log(mission.id, MissionEventType.MISSION_REPLANNED, replan_event.summary)
            return mission

        if mission.state == MissionState.UNDERSTANDING:
            mission = self._transition(mission, MissionState.PLANNING)
            mission = self._transition(mission, MissionState.SCHEDULED)
            mission = self._transition(mission, MissionState.MONITORING)
            self._log(mission.id, MissionEventType.MISSION_PLANNED, decision.plan_summary or "Initial plan created.")
            return mission

        return mission

    def _build_prompt(self, mission: Mission) -> str:
        lines = [
            f"Original goal: {mission.original_goal}",
            f"Mission state: {mission.state.value}",
            f"Duration: {mission.duration}",
            f"Budget: {mission.budget if mission.budget is not None else 'not set'} {mission.currency}",
            f"Location context: {mission.location_context}",
        ]
        if mission.interpreted_requirements:
            lines.append(f"Previously interpreted requirements: {mission.interpreted_requirements}")
        if mission.current_plan:
            lines.append(f"Current plan: {mission.current_plan}")
        if mission.required_items:
            items = "; ".join(
                f"{item.name} ({item.importance.value}, qty {item.quantity})" for item in mission.required_items
            )
            lines.append(f"Required items so far: {items}")
        recent_observations = mission.observations[-3:]
        if recent_observations:
            obs = "; ".join(f"[{o.kind}] {o.description}" for o in recent_observations)
            lines.append(f"Recent observations: {obs}")
        if mission.state == MissionState.REPLANNING:
            lines.append(
                "A new observation may affect the existing plan - decide whether replanning is actually necessary."
            )
        lines.append("Use your tools as needed, then call propose_mission_plan exactly once with your decision.")
        return "\n".join(lines)

    @staticmethod
    def _location_context(household) -> str:
        if household.location is None:
            return "N/A"
        return f"{household.location.address_line}, {household.location.city}"

    def _transition(self, mission: Mission, target: MissionState) -> Mission:
        assert_valid_transition(mission.state, target)
        mission.state = target
        mission.updated_at = utcnow()
        return mission

    def _require_mission(self, mission_id: str) -> Mission:
        mission = self._mission_repository.get_mission(mission_id)
        if mission is None:
            raise MissionNotFoundError(mission_id)
        return mission

    def _log(self, mission_id: str, event_type: MissionEventType, summary: str) -> None:
        self._mission_repository.append_event(MissionEvent(mission_id=mission_id, type=event_type, summary=summary))
