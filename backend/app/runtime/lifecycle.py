"""Deterministic mission lifecycle guard.

Python enforces which state transitions are legal; Gemini (via the mission
runtime) decides *when* to attempt one. Kept as a small lookup table, not a
Python state machine that embeds business logic - the intelligence stays in
the agent, this is only a guard rail.
"""

from __future__ import annotations

from ..models.mission import MissionState

_ALLOWED: dict[MissionState, set[MissionState]] = {
    MissionState.CREATED: {MissionState.UNDERSTANDING, MissionState.FAILED},
    MissionState.UNDERSTANDING: {
        MissionState.WAITING_FOR_USER,
        MissionState.PLANNING,
        MissionState.FAILED,
    },
    MissionState.WAITING_FOR_USER: {MissionState.UNDERSTANDING, MissionState.FAILED},
    MissionState.PLANNING: {
        MissionState.SCHEDULED,
        MissionState.WAITING_FOR_USER,
        MissionState.WAITING_FOR_APPROVAL,
        MissionState.FAILED,
    },
    MissionState.WAITING_FOR_APPROVAL: {MissionState.SCHEDULED, MissionState.FAILED},
    MissionState.SCHEDULED: {
        MissionState.MONITORING,
        MissionState.SHOPPING_ACTIVE,
        MissionState.FAILED,
    },
    MissionState.MONITORING: {
        MissionState.REPLANNING,
        MissionState.SHOPPING_ACTIVE,
        MissionState.COMPLETED,
        MissionState.FAILED,
    },
    MissionState.SHOPPING_ACTIVE: {
        MissionState.REPLANNING,
        MissionState.COMPLETED,
        MissionState.FAILED,
    },
    MissionState.REPLANNING: {
        MissionState.PLANNING,
        MissionState.MONITORING,
        MissionState.SHOPPING_ACTIVE,
        MissionState.FAILED,
    },
    MissionState.COMPLETED: set(),
    MissionState.FAILED: set(),
}

# States where the runtime stops looping and waits for an external event -
# a user answer, an approval, or a resume/observation call.
PAUSE_STATES = {
    MissionState.WAITING_FOR_USER,
    MissionState.WAITING_FOR_APPROVAL,
    MissionState.MONITORING,
    MissionState.SHOPPING_ACTIVE,
    MissionState.COMPLETED,
    MissionState.FAILED,
}


class IllegalMissionTransition(Exception):
    pass


def assert_valid_transition(current: MissionState, target: MissionState) -> None:
    if target == current:
        return
    if target not in _ALLOWED.get(current, set()):
        raise IllegalMissionTransition(f"Cannot move mission from {current.value} to {target.value}")
