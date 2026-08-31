"""Unit tests for the store discovery tool - configured/unavailable
behavior only, no real network calls (see the project's mocking policy:
`_fetch_places` is substituted, never invoked for real)."""

from __future__ import annotations

from app.tools import store_discovery


def test_stores_are_unavailable_when_no_api_key_configured(monkeypatch):
    monkeypatch.setattr(store_discovery.settings, "places_api_key", None)

    result = store_discovery.find_nearby_stores("Chennai", "pharmacy")

    assert result["status"] == "unavailable"
    assert "PLACES_API_KEY" in result["reason"]
    assert result["stores"] == []


def test_stores_are_returned_when_configured_and_provider_succeeds(monkeypatch):
    monkeypatch.setattr(store_discovery.settings, "places_api_key", "test-key")

    def fake_fetch(location: str, store_type: str, api_key: str) -> dict:
        assert location == "Chennai"
        assert store_type == "pharmacy"
        assert api_key == "test-key"
        return {
            "results": [
                {
                    "name": "Apollo Pharmacy",
                    "formatted_address": "12 MG Road, Chennai",
                    "opening_hours": {"open_now": True},
                    "rating": 4.3,
                }
            ]
        }

    monkeypatch.setattr(store_discovery, "_fetch_places", fake_fetch)

    result = store_discovery.find_nearby_stores("Chennai", "pharmacy")

    assert result["status"] == "ok"
    assert result["stores"][0]["name"] == "Apollo Pharmacy"
    assert result["stores"][0]["open_now"] is True


def test_stores_are_unavailable_when_provider_call_fails(monkeypatch):
    monkeypatch.setattr(store_discovery.settings, "places_api_key", "test-key")

    def failing_fetch(location: str, store_type: str, api_key: str) -> dict:
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(store_discovery, "_fetch_places", failing_fetch)

    result = store_discovery.find_nearby_stores("Chennai", "pharmacy")

    assert result["status"] == "unavailable"
    assert "timed out" in result["reason"]
