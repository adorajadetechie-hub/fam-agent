"""In-memory fakes for tests only.

Per the project's mocking policy: fakes are allowed here and only here -
never in `app/`, and the real application never falls back to them. They
implement the same abstract repository/executor interfaces as the
Firestore/ADK production classes, so the runtime logic under test is
exactly what production runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.models.family import FamilyMember
from app.models.household import Household, HouseholdLocation
from app.models._timestamps import utcnow
from app.models.events import HouseholdEvent, MissionEvent
from app.models.inventory import InventoryItem
from app.models.mission import Mission, MissionState
from app.repositories.household_repository import HouseholdNotFoundError, HouseholdRepository
from app.repositories.inventory_repository import InventoryRepository, item_doc_id
from app.repositories.memory_repository import MemoryFact, MemoryRepository
from app.repositories.mission_repository import MissionRepository
from app.runtime.agent_executor import AgentCycleResult, AgentExecutor


class InMemoryHouseholdRepository(HouseholdRepository):
    def __init__(self) -> None:
        self._households: dict[str, Household] = {}
        self._next_member_id = 1
        self._events: dict[str, list[HouseholdEvent]] = {}

    def create_household(self, owner_user_id: str) -> Household:
        household = Household(id=f"household-{len(self._households) + 1}", owner_user_id=owner_user_id)
        self._households[household.id] = household
        return household

    def get_household(self, household_id: str) -> Household | None:
        return self._households.get(household_id)

    def get_household_for_user(self, owner_user_id: str) -> Household | None:
        return next((h for h in self._households.values() if h.owner_user_id == owner_user_id), None)

    def add_member(self, household_id: str, member: FamilyMember) -> FamilyMember:
        household = self._households.get(household_id)
        if household is None:
            raise HouseholdNotFoundError(household_id)
        member_id = member.id or f"member-{self._next_member_id}"
        self._next_member_id += 1
        saved = member.model_copy(update={"id": member_id})
        household.members.append(saved)
        household.updated_at = utcnow()
        return saved

    def update_member(self, household_id: str, member_id: str, member: FamilyMember) -> FamilyMember:
        household = self._households[household_id]
        saved = member.model_copy(update={"id": member_id})
        household.members = [saved if m.id == member_id else m for m in household.members]
        household.updated_at = utcnow()
        return saved

    def remove_member(self, household_id: str, member_id: str) -> None:
        household = self._households[household_id]
        household.members = [m for m in household.members if m.id != member_id]
        household.updated_at = utcnow()

    def update_location(self, household_id: str, location: HouseholdLocation) -> Household:
        household = self._households.get(household_id)
        if household is None:
            raise HouseholdNotFoundError(household_id)
        household.location = location
        household.updated_at = utcnow()
        return household

    def append_event(self, event: HouseholdEvent) -> HouseholdEvent:
        self._events.setdefault(event.household_id, []).append(event)
        return event

    def list_events(self, household_id: str) -> list[HouseholdEvent]:
        return list(self._events.get(household_id, []))


class InMemoryInventoryRepository(InventoryRepository):
    def __init__(self) -> None:
        self._items: dict[str, dict[str, InventoryItem]] = {}

    def list_items(self, household_id: str) -> list[InventoryItem]:
        return list(self._items.get(household_id, {}).values())

    def upsert_item(self, household_id: str, item: InventoryItem) -> InventoryItem:
        self._items.setdefault(household_id, {})[item_doc_id(item.name)] = item
        return item

    def remove_item(self, household_id: str, item_name: str) -> None:
        self._items.get(household_id, {}).pop(item_doc_id(item_name), None)


class InMemoryMemoryRepository(MemoryRepository):
    """Mirrors FirestoreMemoryRepository's real matching behavior (substring
    match, most-recent-first, limited) so a test exercising this fake is
    exercising the same recall logic production runs - not a stub with
    different semantics."""

    def __init__(self) -> None:
        self._facts: dict[str, list[MemoryFact]] = {}

    def save_fact(self, household_id: str, kind: str, content: str) -> MemoryFact:
        fact = MemoryFact(household_id=household_id, kind=kind, content=content)
        self._facts.setdefault(household_id, []).append(fact)
        return fact

    def recall(self, household_id: str, query: str, limit: int = 5) -> list[MemoryFact]:
        query_lower = query.lower().strip()
        facts = list(self._facts.get(household_id, []))
        if query_lower:
            matched = [f for f in facts if query_lower in f.content.lower()]
            if matched:
                facts = matched
        facts.sort(key=lambda f: f.created_at, reverse=True)
        return facts[:limit]


class InMemoryMissionRepository(MissionRepository):
    def __init__(self) -> None:
        self._missions: dict[str, Mission] = {}
        self._events: dict[str, list[MissionEvent]] = {}

    def save_mission(self, mission: Mission) -> Mission:
        self._missions[mission.id] = mission.model_copy(deep=True)
        return mission

    def get_mission(self, mission_id: str) -> Mission | None:
        stored = self._missions.get(mission_id)
        return stored.model_copy(deep=True) if stored else None

    def list_missions_for_household(self, household_id: str) -> list[Mission]:
        return [m.model_copy(deep=True) for m in self._missions.values() if m.household_id == household_id]

    def list_active_missions(self) -> list[Mission]:
        active_states = (MissionState.MONITORING, MissionState.SHOPPING_ACTIVE)
        return [m.model_copy(deep=True) for m in self._missions.values() if m.state in active_states]

    def append_event(self, event: MissionEvent) -> MissionEvent:
        self._events.setdefault(event.mission_id, []).append(event)
        return event

    def list_events(self, mission_id: str) -> list[MissionEvent]:
        return list(self._events.get(mission_id, []))


@dataclass
class ScriptedAgentExecutor(AgentExecutor):
    """Returns pre-scripted decisions in order, one per call to run_cycle -
    stands in for Gemini's reasoning so the deterministic runtime loop can
    be tested without a live model call.

    Defaults to a *compliant* propose_mission_plan call for every cycle
    unless a test overrides `tool_calls_per_decision` for that index - tests
    that specifically exercise the agent decision contract (see
    app.runtime.agent_decision) opt into a non-compliant cycle explicitly;
    every other test gets well-behaved tool-call bookkeeping for free.
    """

    decisions: list[dict] = field(default_factory=list)
    tool_calls_per_decision: list[list[str]] | None = None
    calls: list[dict] = field(default_factory=list)
    _index: int = 0

    # A separate, independently-indexed queue for is_retry=True calls (the
    # mission runtime's bounded consistency-check follow-up - see
    # app.runtime.mission_runtime). Kept apart from `decisions`/`_index`/
    # `calls` on purpose: a retry must never consume a decision a test
    # scripted for the *next real* cycle, and most tests don't care about
    # retry behavior at all - they get a graceful "no new information"
    # response (`{}`) by default, exactly as if Gemini re-confirmed nothing
    # changed. Tests that DO want to exercise the retry path populate
    # `retry_decisions` explicitly.
    retry_decisions: list[dict] = field(default_factory=list)
    retry_calls: list[dict] = field(default_factory=list)
    _retry_index: int = 0

    async def run_cycle(
        self, *, user_id: str, session_id: str, household_id: str, prompt: str, is_retry: bool = False
    ) -> AgentCycleResult:
        if is_retry:
            self.retry_calls.append(
                {"user_id": user_id, "session_id": session_id, "household_id": household_id, "prompt": prompt}
            )
            decision = (
                self.retry_decisions[self._retry_index] if self._retry_index < len(self.retry_decisions) else {}
            )
            self._retry_index += 1
            return AgentCycleResult(decision=decision, tool_calls=["propose_mission_plan"])

        self.calls.append(
            {"user_id": user_id, "session_id": session_id, "household_id": household_id, "prompt": prompt}
        )
        decision = self.decisions[self._index] if self._index < len(self.decisions) else {}
        tool_calls = (
            self.tool_calls_per_decision[self._index]
            if self.tool_calls_per_decision and self._index < len(self.tool_calls_per_decision)
            else ["propose_mission_plan"]
        )
        self._index += 1
        return AgentCycleResult(decision=decision, tool_calls=tool_calls)
