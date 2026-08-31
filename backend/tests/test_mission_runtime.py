"""Tests for the deterministic mission runtime loop - the core autonomous
behavior (understand -> plan -> monitor -> observe -> replan) - using
in-memory fakes instead of Firestore/ADK (see tests/fakes.py and the
project's mocking policy: fakes belong only in tests, never in app/).
"""

from __future__ import annotations

from app.models.mission import ItemStatus, MissionState
from app.runtime.mission_runtime import MAX_TOTAL_CYCLES, MissionRuntime
from tests.fakes import InMemoryHouseholdRepository, InMemoryMissionRepository, ScriptedAgentExecutor


def _make_runtime(agent: ScriptedAgentExecutor, households: InMemoryHouseholdRepository, missions: InMemoryMissionRepository) -> MissionRuntime:
    return MissionRuntime(agent_executor=agent, mission_repository=missions, household_repository=households)


async def test_create_mission_plans_straight_through_when_nothing_is_missing():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Monthly groceries within budget.",
                "plan_summary": "Buy milk and rice this week.",
                "required_items": [{"name": "Milk", "quantity": "4L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan this month's groceries within 20000")

    assert mission.state == MissionState.MONITORING
    assert mission.interpreted_requirements == "Monthly groceries within budget."
    assert mission.required_items[0].name == "Milk"
    assert mission.cycle_count == 1
    events = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_CREATED" in events
    assert "MISSION_PLANNED" in events
    assert "MISSION_PAUSED" in events


async def test_budget_and_duration_are_confirmed_via_retry_when_the_goal_states_them_but_the_decision_omits_them():
    """Reproduces the exact bug this was built to fix: the goal explicitly
    states a budget and a timeframe, Gemini's plan_summary reasons about
    them, but the structured budget/duration arguments come back null on
    the first call. The runtime should notice the goal/decision mismatch
    and ask Gemini to re-confirm - never guess the number itself - and
    when Gemini's follow-up call does supply real values, they persist
    onto the mission."""
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries within budget.",
                "plan_summary": "Planning this week's shopping under the stated budget.",
                "required_items": [],
                "clarifying_question": None,
                # budget/duration deliberately omitted - the bug scenario.
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
        retry_decisions=[
            {
                "plan_summary": "Confirmed: budget 3500 INR, this week.",
                "budget": 3500,
                "currency": "INR",
                "duration": "this week",
            }
        ],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week under ₹3500")

    assert mission.state == MissionState.MONITORING
    assert mission.budget == 3500
    assert mission.currency == "INR"
    assert mission.duration == "this week"
    # The retry is a bounded follow-up, not a new reasoning cycle.
    assert mission.cycle_count == 1
    assert len(agent.retry_calls) == 1
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_PLANNED" in event_types


async def test_a_retry_that_does_not_resolve_the_gap_leaves_the_mission_to_proceed_normally():
    """If Gemini's follow-up call still can't confirm a value (or the fake
    simply has nothing scripted for it, the default), the runtime must not
    fail the mission or fabricate anything - it just keeps going with
    whatever was already decided."""
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Planning this week's shopping.",
                "required_items": [],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
        # No retry_decisions scripted - the fake's default "no new
        # information" response for a retry call.
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")

    assert mission.state == MissionState.MONITORING
    assert mission.duration == "N/A"  # unresolved - never guessed
    assert mission.cycle_count == 1
    assert len(agent.retry_calls) == 1


async def test_create_mission_pauses_for_a_missing_budget_then_resumes_on_answer():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": None,
                "plan_summary": None,
                "required_items": [],
                "clarifying_question": "Would you like to set a budget for this month's shopping?",
            },
            {
                "interpreted_requirements": "Monthly groceries, budget 20000 INR.",
                "plan_summary": "Buy essentials within 20000.",
                "required_items": [],
                "clarifying_question": None,
            },
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this month")
    assert mission.state == MissionState.WAITING_FOR_USER
    assert mission.pending_question is not None

    mission = await runtime.submit_answer(mission.id, "20000 INR is fine")
    assert mission.state == MissionState.MONITORING
    assert mission.pending_question is None
    assert mission.cycle_count == 2


async def test_tool_derived_decision_data_persists_onto_the_mission():
    """The structured fields a decision carries for family constraints,
    inventory impact, weather, stores, route, shopping window, and the
    decision rationale must all land on the Mission - this is the "tool
    results are being lost" fix: without persisting them here, they would
    vanish once the reasoning cycle's session ends."""
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Shop Saturday morning, before the rain.",
                "required_items": [],
                "clarifying_question": None,
                "family_constraints": ["Heart-friendly", "Peanut allergy"],
                "inventory_impact": ["Rice already available", "Milk running low"],
                "weather_decision": {
                    "summary": "Rain expected after noon",
                    "affects_plan": True,
                    "recommended_window": "Saturday, 9-11 AM",
                    "reason": "Avoids the afternoon rain.",
                },
                "store_recommendations": [
                    {"name": "Green Valley Supermarket", "reason": "closest option", "distance": "1.2 km"}
                ],
                "route_plan": {"ordered_stops": ["Green Valley Supermarket"], "eta_minutes": 18},
                "shopping_window": "Saturday morning",
                "decision_summary": "Moved shopping to Saturday morning to beat the afternoon rain.",
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries")

    assert mission.family_constraints == ["Heart-friendly", "Peanut allergy"]
    assert mission.inventory_impact == ["Rice already available", "Milk running low"]
    assert mission.weather_decision is not None
    assert mission.weather_decision.affects_plan is True
    assert mission.weather_decision.recommended_window == "Saturday, 9-11 AM"
    assert mission.store_recommendations[0].name == "Green Valley Supermarket"
    assert mission.route_plan is not None
    assert mission.route_plan.eta_minutes == 18
    assert mission.shopping_window == "Saturday morning"
    assert mission.decision_summary == "Moved shopping to Saturday morning to beat the afternoon rain."


async def test_tool_derived_decision_data_defaults_stay_empty_when_nothing_was_offered():
    """A decision that doesn't mention any of the tool-derived fields must
    leave the mission's corresponding fields at their empty defaults -
    never fabricated placeholder content."""
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy the usual essentials.",
                "required_items": [],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries")

    assert mission.family_constraints == []
    assert mission.inventory_impact == []
    assert mission.weather_decision is None
    assert mission.store_recommendations == []
    assert mission.route_plan is None
    assert mission.shopping_window is None
    assert mission.decision_summary is None


async def test_observation_triggers_replanning_and_records_history():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Shop Saturday morning.",
                "required_items": [],
                "clarifying_question": None,
            },
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Moved shopping earlier due to rain forecast.",
                "required_items": [],
                "clarifying_question": None,
            },
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")
    assert mission.state == MissionState.MONITORING

    mission = await runtime.ingest_observation(mission.id, kind="weather", description="Heavy rain forecast for Saturday", simulated=True)

    assert mission.state == MissionState.MONITORING
    assert len(mission.replanning_history) == 1
    assert "rain" in mission.replanning_history[0].reason.lower()
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "EXTERNAL_OBSERVATION_RECEIVED" in event_types
    assert "REPLAN_REQUESTED" in event_types
    assert "MISSION_REPLANNED" in event_types


async def test_observation_defaults_to_not_simulated():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {"interpreted_requirements": "x", "plan_summary": "Initial plan.", "required_items": [], "clarifying_question": None},
            {"interpreted_requirements": "x", "plan_summary": "Replanned.", "required_items": [], "clarifying_question": None},
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")

    # A real external event source would never pass `simulated` - the
    # default must be False, not the old demo-oriented True.
    mission = await runtime.ingest_observation(mission.id, kind="store_closure", description="Market closed today")

    assert mission.observations[-1].simulated is False


async def test_explicit_simulated_flag_is_still_honored_for_manual_and_test_calls():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {"interpreted_requirements": "x", "plan_summary": "Initial plan.", "required_items": [], "clarifying_question": None},
            {"interpreted_requirements": "x", "plan_summary": "Replanned.", "required_items": [], "clarifying_question": None},
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")

    mission = await runtime.ingest_observation(
        mission.id, kind="weather", description="Rain", simulated=True
    )

    assert mission.observations[-1].simulated is True


async def test_duplicate_observation_is_ignored():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {"interpreted_requirements": "x", "plan_summary": "Initial plan.", "required_items": [], "clarifying_question": None},
            {"interpreted_requirements": "x", "plan_summary": "Replanned.", "required_items": [], "clarifying_question": None},
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")

    mission = await runtime.ingest_observation(mission.id, kind="weather", description="Rain", idempotency_key="weather-rain-1")
    assert len(mission.observations) == 1
    observation_count_after_first = len(mission.observations)

    # Same idempotency key again - must be a no-op, not a second replan cycle.
    mission = await runtime.ingest_observation(mission.id, kind="weather", description="Rain", idempotency_key="weather-rain-1")
    assert len(mission.observations) == observation_count_after_first
    assert len(mission.replanning_history) == 1


async def test_loop_limit_protection_fails_the_mission_instead_of_looping_forever():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    # Every decision keeps asking a *different* clarifying question, forcing
    # the runtime to keep cycling if it didn't cap total cycles.
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": None,
                "plan_summary": None,
                "required_items": [],
                "clarifying_question": f"Question {i}?",
            }
            for i in range(MAX_TOTAL_CYCLES + 5)
        ],
        tool_calls_per_decision=[["propose_mission_plan"] for _ in range(MAX_TOTAL_CYCLES + 5)],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")

    # Keep "answering" to force more cycles until the ceiling kicks in.
    guard = 0
    while mission.state == MissionState.WAITING_FOR_USER and guard < MAX_TOTAL_CYCLES + 5:
        mission = await runtime.submit_answer(mission.id, "some answer")
        guard += 1

    assert mission.state == MissionState.FAILED
    assert mission.cycle_count <= MAX_TOTAL_CYCLES + 1
    assert mission.completion_result is not None


async def test_weather_check_ingests_observation_and_replans_when_forecast_is_ok(monkeypatch):
    import app.runtime.mission_runtime as mission_runtime_module

    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {"interpreted_requirements": "x", "plan_summary": "Initial plan.", "required_items": [], "clarifying_question": None},
            {"interpreted_requirements": "x", "plan_summary": "Moved shopping earlier.", "required_items": [], "clarifying_question": None},
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.MONITORING

    def fake_forecast(location: str) -> dict:
        return {
            "status": "ok",
            "location": location,
            "forecast": [
                {"at": "2026-08-30 09:00:00", "summary": "heavy rain", "temperature_c": 22.0, "precipitation_probability": 0.9}
            ],
        }

    monkeypatch.setattr(mission_runtime_module, "get_weather_forecast", fake_forecast)

    updated = await runtime.check_weather_for_active_missions()

    assert len(updated) == 1
    assert updated[0].id == mission.id
    assert len(updated[0].replanning_history) == 1
    assert updated[0].observations[-1].kind == "weather"
    assert "heavy rain" in updated[0].observations[-1].description
    assert updated[0].observations[-1].simulated is False


async def test_weather_check_skips_missions_when_forecast_is_unavailable(monkeypatch):
    import app.runtime.mission_runtime as mission_runtime_module

    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {"interpreted_requirements": "x", "plan_summary": "Initial plan.", "required_items": [], "clarifying_question": None},
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.MONITORING

    def unavailable_forecast(location: str) -> dict:
        return {"status": "unavailable", "location": location, "reason": "not configured", "forecast": []}

    monkeypatch.setattr(mission_runtime_module, "get_weather_forecast", unavailable_forecast)

    updated = await runtime.check_weather_for_active_missions()

    assert updated == []
    refreshed = missions.get_mission(mission.id)
    assert refreshed.observations == []
    assert refreshed.replanning_history == []


async def test_weather_check_ignores_missions_not_in_an_active_state(monkeypatch):
    import app.runtime.mission_runtime as mission_runtime_module

    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": None,
                "plan_summary": None,
                "required_items": [],
                "clarifying_question": "What is your budget?",
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.WAITING_FOR_USER

    calls = []

    def tracking_forecast(location: str) -> dict:
        calls.append(location)
        return {"status": "ok", "location": location, "forecast": []}

    monkeypatch.setattr(mission_runtime_module, "get_weather_forecast", tracking_forecast)

    updated = await runtime.check_weather_for_active_missions()

    assert updated == []
    assert calls == []  # mission isn't MONITORING/SHOPPING_ACTIVE - never even checked


async def test_missing_propose_mission_plan_call_fails_the_mission_clearly():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Shop Saturday morning.",
                "required_items": [],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["get_family_profile"]],  # never called propose_mission_plan
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")

    assert mission.state == MissionState.FAILED
    assert mission.completion_result is not None
    assert "propose_mission_plan" in mission.completion_result.summary
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_FAILED" in event_types


async def test_multiple_propose_mission_plan_calls_fails_the_mission_clearly():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Shop Saturday morning.",
                "required_items": [],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan", "propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")

    assert mission.state == MissionState.FAILED
    assert mission.completion_result is not None
    assert "propose_mission_plan" in mission.completion_result.summary
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_FAILED" in event_types


async def test_malformed_decision_shape_fails_the_mission_clearly():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Shop Saturday morning.",
                # Not a valid ItemImportance value - Pydantic must reject this.
                "required_items": [{"name": "Milk", "quantity": "4L", "importance": "extremely-urgent"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")

    assert mission.state == MissionState.FAILED
    assert mission.completion_result is not None
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_FAILED" in event_types


async def test_empty_decision_dict_fails_the_mission_clearly():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[{}],  # no plan_summary, no clarifying_question - not a real decision
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this week")

    assert mission.state == MissionState.FAILED
    assert mission.completion_result is not None
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_FAILED" in event_types


async def test_clarifying_question_only_decision_is_still_valid():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": None,
                "plan_summary": None,
                "required_items": [],
                "clarifying_question": "What's your budget for this month?",
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)

    mission = await runtime.create_mission(household.id, "Plan groceries for this month")

    assert mission.state == MissionState.WAITING_FOR_USER
    assert mission.pending_question == "What's your budget for this month?"
    assert mission.completion_result is None



async def test_start_shopping_transitions_from_monitoring_and_logs_event():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.MONITORING

    mission = await runtime.start_shopping(mission.id)

    assert mission.state == MissionState.SHOPPING_ACTIVE
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "SHOPPING_STARTED" in event_types


async def test_start_shopping_from_a_non_monitoring_state_raises():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": None,
                "plan_summary": None,
                "required_items": [],
                "clarifying_question": "What's your budget?",
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.WAITING_FOR_USER

    try:
        await runtime.start_shopping(mission.id)
        assert False, "expected ValueError"
    except ValueError:
        pass


async def test_mark_item_status_completed_persists_without_triggering_replanning():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    mission = await runtime.start_shopping(mission.id)

    mission = await runtime.mark_item_status(mission.id, "Milk", ItemStatus.COMPLETED)

    assert mission.state == MissionState.SHOPPING_ACTIVE
    assert mission.required_items[0].status == ItemStatus.COMPLETED
    assert len(mission.replanning_history) == 0


async def test_mark_item_status_unavailable_triggers_replanning_and_returns_to_shopping_active():
    """Regression test for the resume_state bug: an item going unavailable
    mid-shopping must route through the generic replanning mechanism and
    then return the mission to SHOPPING_ACTIVE, not incorrectly reset it
    to MONITORING."""
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            },
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Substitute oat milk since dairy milk is unavailable.",
                "required_items": [{"name": "Oat milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            },
        ],
        tool_calls_per_decision=[["propose_mission_plan"], ["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    mission = await runtime.start_shopping(mission.id)
    assert mission.state == MissionState.SHOPPING_ACTIVE

    mission = await runtime.mark_item_status(mission.id, "Milk", ItemStatus.UNAVAILABLE)

    assert mission.state == MissionState.SHOPPING_ACTIVE
    assert len(mission.replanning_history) == 1
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "REPLAN_REQUESTED" in event_types
    assert "MISSION_REPLANNED" in event_types


async def test_mark_item_status_for_unknown_item_raises():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    mission = await runtime.start_shopping(mission.id)

    try:
        await runtime.mark_item_status(mission.id, "Bread", ItemStatus.COMPLETED)
        assert False, "expected ValueError"
    except ValueError:
        pass


async def test_mark_item_status_requires_shopping_active_state():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.MONITORING

    try:
        await runtime.mark_item_status(mission.id, "Milk", ItemStatus.COMPLETED)
        assert False, "expected ValueError"
    except ValueError:
        pass


async def test_complete_mission_aggregates_item_statuses_and_transitions_to_completed():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk and bread this week.",
                "required_items": [
                    {"name": "Milk", "quantity": "2L", "importance": "essential"},
                    {"name": "Bread", "quantity": "1 loaf", "importance": "important"},
                ],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    mission = await runtime.start_shopping(mission.id)
    mission = await runtime.mark_item_status(mission.id, "Milk", ItemStatus.COMPLETED)
    mission = await runtime.mark_item_status(mission.id, "Bread", ItemStatus.SKIPPED)

    mission = await runtime.complete_mission(mission.id)

    assert mission.state == MissionState.COMPLETED
    assert mission.completion_result is not None
    assert mission.completion_result.items_fulfilled == ["Milk"]
    assert mission.completion_result.items_unfulfilled == ["Bread"]
    event_types = [e.type.value for e in missions.list_events(mission.id)]
    assert "MISSION_COMPLETED" in event_types


async def test_complete_mission_requires_shopping_active_state():
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Weekly groceries.",
                "plan_summary": "Buy milk this week.",
                "required_items": [{"name": "Milk", "quantity": "2L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ],
        tool_calls_per_decision=[["propose_mission_plan"]],
    )
    runtime = _make_runtime(agent, households, missions)
    mission = await runtime.create_mission(household.id, "Plan groceries")
    assert mission.state == MissionState.MONITORING

    try:
        await runtime.complete_mission(mission.id)
        assert False, "expected ValueError"
    except ValueError:
        pass
