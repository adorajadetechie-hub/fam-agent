"""Unit tests for `list_active_missions` against the in-memory fake (see
tests/fakes.py and the project's mocking policy - the Firestore
implementation itself needs a real/emulated Firestore to exercise, so this
tests the same abstract contract the fake and the Firestore class both
implement)."""

from __future__ import annotations

from app.models.mission import Mission, MissionState
from tests.fakes import InMemoryMissionRepository


def _mission(mission_id: str, state: MissionState) -> Mission:
    return Mission(id=mission_id, household_id="household-1", original_goal="Plan groceries", state=state)


def test_list_active_missions_returns_only_monitoring_and_shopping_active():
    repo = InMemoryMissionRepository()
    repo.save_mission(_mission("m-created", MissionState.CREATED))
    repo.save_mission(_mission("m-monitoring", MissionState.MONITORING))
    repo.save_mission(_mission("m-shopping", MissionState.SHOPPING_ACTIVE))
    repo.save_mission(_mission("m-waiting", MissionState.WAITING_FOR_USER))
    repo.save_mission(_mission("m-failed", MissionState.FAILED))
    repo.save_mission(_mission("m-completed", MissionState.COMPLETED))

    active_ids = {m.id for m in repo.list_active_missions()}

    assert active_ids == {"m-monitoring", "m-shopping"}


def test_list_active_missions_is_empty_when_nothing_is_active():
    repo = InMemoryMissionRepository()
    repo.save_mission(_mission("m-created", MissionState.CREATED))

    assert repo.list_active_missions() == []
