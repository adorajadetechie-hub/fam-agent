"""Mission repository - Firestore-backed persistence for missions and their
event log.

Collection layout:
    missions/{mission_id}                 -> full Mission document (overwritten each save;
                                              simple and sufficient at this scale - a
                                              higher-traffic version would do partial field
                                              updates instead)
    missions/{mission_id}/events/{event_id} -> append-only MissionEvent log for observability
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models.events import MissionEvent
from ..models.mission import Mission


class MissionNotFoundError(LookupError):
    pass


class MissionRepository(ABC):
    @abstractmethod
    def save_mission(self, mission: Mission) -> Mission: ...

    @abstractmethod
    def get_mission(self, mission_id: str) -> Mission | None: ...

    @abstractmethod
    def list_missions_for_household(self, household_id: str) -> list[Mission]: ...

    @abstractmethod
    def list_active_missions(self) -> list[Mission]:
        """Every mission currently in a resumable state (MONITORING or
        SHOPPING_ACTIVE) across all households - what a scheduled adapter
        (e.g. a weather check, see `MissionRuntime.check_weather_for_active_missions`)
        needs to decide which missions might be worth feeding a new
        observation."""
        ...

    @abstractmethod
    def append_event(self, event: MissionEvent) -> MissionEvent: ...

    @abstractmethod
    def list_events(self, mission_id: str) -> list[MissionEvent]: ...


from functools import lru_cache


@lru_cache(maxsize=1)
def get_mission_repository() -> "MissionRepository":
    return FirestoreMissionRepository()


class FirestoreMissionRepository(MissionRepository):
    def __init__(self, client=None) -> None:
        from .firestore_client import get_firestore_client

        self._db = client or get_firestore_client()

    def _mission_ref(self, mission_id: str):
        return self._db.collection("missions").document(mission_id)

    def save_mission(self, mission: Mission) -> Mission:
        self._mission_ref(mission.id).set(mission.model_dump(mode="json"))
        return mission

    def get_mission(self, mission_id: str) -> Mission | None:
        snap = self._mission_ref(mission_id).get()
        if not snap.exists:
            return None
        return Mission.model_validate(snap.to_dict())

    def list_missions_for_household(self, household_id: str) -> list[Mission]:
        query = self._db.collection("missions").where("household_id", "==", household_id)
        return [Mission.model_validate(doc.to_dict()) for doc in query.stream()]

    def list_active_missions(self) -> list[Mission]:
        # Two simple equality queries instead of a single `in` query - keeps
        # this working across Firestore client versions without depending on
        # `in`-query support, and there are only two active states.
        missions: dict[str, Mission] = {}
        for state in ("monitoring", "shopping_active"):
            query = self._db.collection("missions").where("state", "==", state)
            for doc in query.stream():
                mission = Mission.model_validate(doc.to_dict())
                missions[mission.id] = mission
        return list(missions.values())

    def append_event(self, event: MissionEvent) -> MissionEvent:
        self._mission_ref(event.mission_id).collection("events").document(event.id).set(
            event.model_dump(mode="json")
        )
        return event

    def list_events(self, mission_id: str) -> list[MissionEvent]:
        events_ref = self._mission_ref(mission_id).collection("events").order_by("created_at")
        return [MissionEvent.model_validate(doc.to_dict()) for doc in events_ref.stream()]
