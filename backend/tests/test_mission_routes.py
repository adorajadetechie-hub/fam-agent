"""Integration tests for the mission API - real routes, fake
repositories/agent executor via dependency_overrides. Same execution caveat
as test_household_routes.py (needs requirements-dev.txt to run). The
`client` fixture configures a real `API_AUTH_TOKEN` and sends it on every
request; see `tests/test_api_auth.py` for the guard's own
missing/invalid/unconfigured tests, and
`test_weather_check_route_is_not_gated_by_api_auth_token` below for why
the scheduler-only route is unaffected either way.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.dependencies import get_mission_runtime
from app.main import app
from app.repositories.household_repository import get_household_repository
from app.repositories.mission_repository import get_mission_repository
from app.runtime.mission_runtime import MissionRuntime
from tests.fakes import InMemoryHouseholdRepository, InMemoryMissionRepository, ScriptedAgentExecutor


@pytest.fixture()
def wiring():
    households = InMemoryHouseholdRepository()
    missions = InMemoryMissionRepository()
    agent = ScriptedAgentExecutor(
        decisions=[
            {
                "interpreted_requirements": "Monthly groceries within budget.",
                "plan_summary": "Buy essentials this week.",
                "required_items": [{"name": "Milk", "quantity": "4L", "importance": "essential"}],
                "clarifying_question": None,
            }
        ]
    )
    runtime = MissionRuntime(agent_executor=agent, mission_repository=missions, household_repository=households)

    app.dependency_overrides[get_household_repository] = lambda: households
    app.dependency_overrides[get_mission_repository] = lambda: missions
    app.dependency_overrides[get_mission_runtime] = lambda: runtime

    yield households, missions, agent
    app.dependency_overrides.clear()


@pytest.fixture()
def client(wiring, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_auth_token", "test-token")
    with TestClient(app) as test_client:
        test_client.headers["X-Fam-Agent-Token"] = "test-token"
        yield test_client


def test_create_mission_end_to_end_through_the_api(client, wiring):
    households, _missions, _agent = wiring
    household = households.create_household("user-1")

    response = client.post(
        "/v1/missions", json={"household_id": household.id, "goal": "Plan this month's groceries within 20000"}
    )
    assert response.status_code == 201
    mission = response.json()
    assert mission["state"] == "monitoring"
    assert mission["required_items"][0]["name"] == "Milk"

    events = client.get(f"/v1/missions/{mission['id']}/events").json()
    event_types = [e["type"] for e in events]
    assert "MISSION_CREATED" in event_types
    assert "MISSION_PLANNED" in event_types


def test_create_mission_for_unknown_household_is_404(client):
    response = client.post("/v1/missions", json={"household_id": "does-not-exist", "goal": "Plan groceries"})
    assert response.status_code == 404


def test_simulated_observation_endpoint_triggers_replanning(client, wiring):
    households, _missions, agent = wiring
    household = households.create_household("user-1")
    created = client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}).json()

    agent.decisions.append(
        {
            "interpreted_requirements": "Monthly groceries within budget.",
            "plan_summary": "Moved shopping earlier due to rain.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    response = client.post(
        f"/v1/missions/{created['id']}/observations",
        json={"kind": "weather", "description": "Heavy rain forecast", "simulated": True},
    )
    assert response.status_code == 200
    mission = response.json()
    assert len(mission["replanning_history"]) == 1


def test_observation_without_simulated_field_defaults_to_not_simulated(client, wiring):
    """A real external event source would never send `simulated` at all -
    the endpoint must persist it as False, not the old demo default of
    True."""
    households, _missions, agent = wiring
    household = households.create_household("user-1")
    created = client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}).json()

    agent.decisions.append(
        {
            "interpreted_requirements": "Monthly groceries within budget.",
            "plan_summary": "Moved shopping earlier due to a store closure.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    response = client.post(
        f"/v1/missions/{created['id']}/observations",
        json={"kind": "store_closure", "description": "Usual market is closed today"},
    )
    assert response.status_code == 200
    mission = response.json()
    assert mission["observations"][-1]["simulated"] is False


def _configure_weather_check_forecast(monkeypatch):
    """Shared setup for weather-check tests: a fake forecast fetch that
    never hits the real network (see the project's mocking policy)."""
    import app.runtime.mission_runtime as mission_runtime_module

    def fake_forecast(location: str) -> dict:
        return {
            "status": "ok",
            "location": location,
            "forecast": [
                {"at": "2026-08-30 09:00:00", "summary": "heavy rain", "temperature_c": 22.0, "precipitation_probability": 0.9}
            ],
        }

    monkeypatch.setattr(mission_runtime_module, "get_weather_forecast", fake_forecast)


def test_weather_check_with_no_scheduler_token_configured_fails_closed(client, wiring, monkeypatch):
    from app.config import settings

    households, _missions, agent = wiring
    household = households.create_household("user-1")
    client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"})
    agent.decisions.append(
        {
            "interpreted_requirements": "x",
            "plan_summary": "Moved shopping earlier due to weather.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    monkeypatch.setattr(settings, "scheduler_token", None)
    _configure_weather_check_forecast(monkeypatch)

    response = client.post("/v1/missions/weather-check", headers={"X-Scheduler-Token": "anything"})

    assert response.status_code == 503
    # Never ran - the adapter never invoked the agent again, so the second
    # queued decision (appended above) is still unconsumed and no second
    # call was recorded. (agent.decisions still has 2 entries - the second
    # one was queued but never read - so asserting on it would be wrong;
    # _index/calls reflect how many cycles actually ran.)
    assert agent._index == 1
    assert len(agent.calls) == 1


def test_weather_check_with_missing_header_is_forbidden(client, wiring, monkeypatch):
    from app.config import settings

    households, _missions, agent = wiring
    household = households.create_household("user-1")
    client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"})
    monkeypatch.setattr(settings, "scheduler_token", "correct-token")
    _configure_weather_check_forecast(monkeypatch)

    response = client.post("/v1/missions/weather-check")

    assert response.status_code == 403


def test_weather_check_with_wrong_header_is_forbidden(client, wiring, monkeypatch):
    from app.config import settings

    households, _missions, agent = wiring
    household = households.create_household("user-1")
    client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"})
    monkeypatch.setattr(settings, "scheduler_token", "correct-token")
    _configure_weather_check_forecast(monkeypatch)

    response = client.post("/v1/missions/weather-check", headers={"X-Scheduler-Token": "wrong-token"})

    assert response.status_code == 403


def test_weather_check_endpoint_replans_active_missions_from_real_forecast_data(client, wiring, monkeypatch):
    from app.config import settings

    households, _missions, agent = wiring
    household = households.create_household("user-1")
    created = client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}).json()

    agent.decisions.append(
        {
            "interpreted_requirements": "Monthly groceries within budget.",
            "plan_summary": "Moved shopping earlier due to weather.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    monkeypatch.setattr(settings, "scheduler_token", "correct-token")
    _configure_weather_check_forecast(monkeypatch)

    response = client.post("/v1/missions/weather-check", headers={"X-Scheduler-Token": "correct-token"})

    assert response.status_code == 200
    updated = response.json()
    assert len(updated) == 1
    assert updated[0]["id"] == created["id"]
    assert len(updated[0]["replanning_history"]) == 1


def test_weather_check_route_is_not_gated_by_api_auth_token(client, wiring, monkeypatch):
    """The scheduler-only route uses its own X-Scheduler-Token secret,
    never the user-facing API_AUTH_TOKEN guard (see app/api/auth.py) -
    unsetting api_auth_token must not affect this route either way."""
    from app.config import settings

    households, _missions, agent = wiring
    household = households.create_household("user-1")
    client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"})
    agent.decisions.append(
        {
            "interpreted_requirements": "x",
            "plan_summary": "Moved shopping earlier due to weather.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    monkeypatch.setattr(settings, "api_auth_token", None)
    monkeypatch.setattr(settings, "scheduler_token", "correct-token")
    _configure_weather_check_forecast(monkeypatch)

    response = client.post(
        "/v1/missions/weather-check", headers={"X-Scheduler-Token": "correct-token"}
    )

    assert response.status_code == 200

def test_idempotency_key_prevents_duplicate_observation_and_replan(client, wiring):
    households, _missions, agent = wiring
    household = households.create_household("user-1")
    created = client.post("/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}).json()

    agent.decisions.append(
        {
            "interpreted_requirements": "Monthly groceries within budget.",
            "plan_summary": "Moved shopping earlier due to rain.",
            "required_items": [],
            "clarifying_question": None,
        }
    )
    body = {
        "kind": "weather",
        "description": "Heavy rain forecast",
        "idempotency_key": "weather-rain-2026-08-30",
    }
    first = client.post(f"/v1/missions/{created['id']}/observations", json=body)
    assert first.status_code == 200
    assert len(first.json()["replanning_history"]) == 1

    # Retried delivery of the same event (same idempotency_key) must be a
    # safe no-op, not a second observation or a second replan cycle.
    second = client.post(f"/v1/missions/{created['id']}/observations", json=body)
    assert second.status_code == 200
    mission = second.json()
    assert len(mission["replanning_history"]) == 1
    assert len(mission["observations"]) == 1


def test_shopping_lifecycle_end_to_end_through_the_api(client, wiring):
    households, _missions, _agent = wiring
    household = households.create_household("user-1")
    created = client.post(
        "/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}
    ).json()
    assert created["state"] == "monitoring"

    started = client.post(f"/v1/missions/{created['id']}/shopping/start")
    assert started.status_code == 200
    assert started.json()["state"] == "shopping_active"

    marked = client.post(
        f"/v1/missions/{created['id']}/shopping/items", json={"item_name": "Milk", "status": "completed"}
    )
    assert marked.status_code == 200
    assert marked.json()["required_items"][0]["status"] == "completed"

    completed = client.post(f"/v1/missions/{created['id']}/complete")
    assert completed.status_code == 200
    mission = completed.json()
    assert mission["state"] == "completed"
    assert mission["completion_result"]["items_fulfilled"] == ["Milk"]

    events = client.get(f"/v1/missions/{created['id']}/events").json()
    event_types = [e["type"] for e in events]
    assert "SHOPPING_STARTED" in event_types
    assert "MISSION_COMPLETED" in event_types


def test_shopping_actions_before_shopping_has_started_are_409(client, wiring):
    households, _missions, _agent = wiring
    household = households.create_household("user-1")
    created = client.post(
        "/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}
    ).json()
    assert created["state"] == "monitoring"

    marked = client.post(
        f"/v1/missions/{created['id']}/shopping/items", json={"item_name": "Milk", "status": "completed"}
    )
    assert marked.status_code == 409

    completed = client.post(f"/v1/missions/{created['id']}/complete")
    assert completed.status_code == 409


def test_marking_an_item_unavailable_through_the_api_replans_and_stays_in_shopping(client, wiring):
    households, _missions, agent = wiring
    household = households.create_household("user-1")
    created = client.post(
        "/v1/missions", json={"household_id": household.id, "goal": "Plan groceries"}
    ).json()
    client.post(f"/v1/missions/{created['id']}/shopping/start")

    agent.decisions.append(
        {
            "interpreted_requirements": "Monthly groceries within budget.",
            "plan_summary": "Substitute oat milk since dairy milk is unavailable.",
            "required_items": [{"name": "Oat milk", "quantity": "2L", "importance": "essential"}],
            "clarifying_question": None,
        }
    )
    response = client.post(
        f"/v1/missions/{created['id']}/shopping/items", json={"item_name": "Milk", "status": "unavailable"}
    )

    assert response.status_code == 200
    mission = response.json()
    # Regression coverage for the resume_state fix: replanning triggered
    # mid-shopping must land back in shopping_active, not monitoring.
    assert mission["state"] == "shopping_active"
    assert len(mission["replanning_history"]) == 1
