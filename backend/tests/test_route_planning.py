"""Unit tests for the route planning tool - configured/unavailable
behavior only, no real network calls (see the project's mocking policy:
`_fetch_route` is substituted, never invoked for real)."""

from __future__ import annotations

from app.tools import route_planning


def test_route_is_unavailable_when_there_are_no_stops(monkeypatch):
    monkeypatch.setattr(route_planning.settings, "directions_api_key", "test-key")

    result = route_planning.plan_route("12 MG Road, Chennai", [])

    assert result["status"] == "unavailable"
    assert result["ordered_stops"] == []
    assert result["eta_minutes"] is None


def test_route_is_unavailable_when_no_api_key_configured(monkeypatch):
    monkeypatch.setattr(route_planning.settings, "directions_api_key", None)

    result = route_planning.plan_route("12 MG Road, Chennai", ["Pharmacy", "Vegetable market"])

    assert result["status"] == "unavailable"
    assert "DIRECTIONS_API_KEY" in result["reason"]
    assert result["ordered_stops"] == []
    assert result["eta_minutes"] is None


def test_route_is_returned_when_configured_and_provider_succeeds(monkeypatch):
    monkeypatch.setattr(route_planning.settings, "directions_api_key", "test-key")

    def fake_fetch(origin: str, stops: list[str], api_key: str) -> dict:
        assert origin == "12 MG Road, Chennai"
        assert stops == ["Pharmacy", "Vegetable market"]
        assert api_key == "test-key"
        return {
            "status": "OK",
            "routes": [
                {
                    "waypoint_order": [1, 0],
                    "legs": [
                        {"duration": {"value": 300}},
                        {"duration": {"value": 420}},
                        {"duration": {"value": 180}},
                    ],
                }
            ],
        }

    monkeypatch.setattr(route_planning, "_fetch_route", fake_fetch)

    result = route_planning.plan_route("12 MG Road, Chennai", ["Pharmacy", "Vegetable market"])

    assert result["status"] == "ok"
    assert result["ordered_stops"] == ["Vegetable market", "Pharmacy"]
    assert result["eta_minutes"] == 15  # (300 + 420 + 180) / 60


def test_route_is_unavailable_when_provider_returns_no_routes(monkeypatch):
    monkeypatch.setattr(route_planning.settings, "directions_api_key", "test-key")

    def fake_fetch(origin: str, stops: list[str], api_key: str) -> dict:
        return {"status": "ZERO_RESULTS", "routes": []}

    monkeypatch.setattr(route_planning, "_fetch_route", fake_fetch)

    result = route_planning.plan_route("12 MG Road, Chennai", ["Pharmacy"])

    assert result["status"] == "unavailable"
    assert result["reason"] == "ZERO_RESULTS"


def test_route_is_unavailable_when_provider_call_fails(monkeypatch):
    monkeypatch.setattr(route_planning.settings, "directions_api_key", "test-key")

    def failing_fetch(origin: str, stops: list[str], api_key: str) -> dict:
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(route_planning, "_fetch_route", failing_fetch)

    result = route_planning.plan_route("12 MG Road, Chennai", ["Pharmacy"])

    assert result["status"] == "unavailable"
    assert "timed out" in result["reason"]
