"""Unit tests for the weather tool - configured/unavailable behavior only,
no real network calls (see the project's mocking policy: `_fetch_forecast`
is substituted, never invoked for real)."""

from __future__ import annotations

from app.tools import weather


def test_forecast_is_unavailable_when_no_api_key_configured(monkeypatch):
    monkeypatch.setattr(weather.settings, "weather_api_key", None)

    result = weather.get_weather_forecast("Bengaluru")

    assert result["status"] == "unavailable"
    assert "WEATHER_API_KEY" in result["reason"]
    assert result["forecast"] == []


def test_forecast_is_returned_when_configured_and_provider_succeeds(monkeypatch):
    monkeypatch.setattr(weather.settings, "weather_api_key", "test-key")

    def fake_fetch(location: str, api_key: str) -> dict:
        assert location == "Bengaluru"
        assert api_key == "test-key"
        return {
            "list": [
                {
                    "dt_txt": "2026-08-30 09:00:00",
                    "weather": [{"description": "light rain"}],
                    "main": {"temp": 24.5},
                    "pop": 0.8,
                }
            ]
        }

    monkeypatch.setattr(weather, "_fetch_forecast", fake_fetch)

    result = weather.get_weather_forecast("Bengaluru")

    assert result["status"] == "ok"
    assert result["forecast"][0]["summary"] == "light rain"
    assert result["forecast"][0]["precipitation_probability"] == 0.8


def test_forecast_is_unavailable_when_provider_call_fails(monkeypatch):
    monkeypatch.setattr(weather.settings, "weather_api_key", "test-key")

    def failing_fetch(location: str, api_key: str) -> dict:
        raise TimeoutError("provider timed out")

    monkeypatch.setattr(weather, "_fetch_forecast", failing_fetch)

    result = weather.get_weather_forecast("Bengaluru")

    assert result["status"] == "unavailable"
    assert "timed out" in result["reason"]
