"""Unit tests for the deterministic lifecycle guard - no fakes needed, this
is pure logic."""

from __future__ import annotations

import pytest

from app.models.mission import MissionState
from app.runtime.lifecycle import IllegalMissionTransition, assert_valid_transition


def test_created_can_move_to_understanding():
    assert_valid_transition(MissionState.CREATED, MissionState.UNDERSTANDING)


def test_same_state_is_always_a_no_op():
    for state in MissionState:
        assert_valid_transition(state, state)


def test_terminal_states_reject_every_transition():
    for target in MissionState:
        if target == MissionState.COMPLETED:
            continue
        with pytest.raises(IllegalMissionTransition):
            assert_valid_transition(MissionState.COMPLETED, target)


def test_cannot_skip_understanding_straight_to_monitoring():
    with pytest.raises(IllegalMissionTransition):
        assert_valid_transition(MissionState.CREATED, MissionState.MONITORING)


def test_replanning_returns_to_monitoring_or_planning_only():
    assert_valid_transition(MissionState.REPLANNING, MissionState.MONITORING)
    assert_valid_transition(MissionState.REPLANNING, MissionState.PLANNING)
    with pytest.raises(IllegalMissionTransition):
        assert_valid_transition(MissionState.REPLANNING, MissionState.COMPLETED)
