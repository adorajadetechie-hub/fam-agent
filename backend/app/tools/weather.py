"""Weather forecast tool.

`get_weather_forecast` calls a real weather API when a provider key is
configured (see `WEATHER_API_KEY` in `backend/.env.example`, read via
`app.config.settings`), and otherwise returns a clearly labeled
`status: "unavailable"` response with a reason - never a fabricated
forecast. `_fetch_forecast` is kept as its own module-level function purely
so tests can substitute it and exercise both code paths without making a
real network call (see the project's mocking policy).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..config import settings

_FORECAST_URL = "https://api.openweathermap.org/data/2.5/forecast"


def _fetch_forecast(location: str, api_key: str) -> dict:
    """Real HTTP call to the configured weather provider."""
    query = urllib.parse.urlencode({"q": location, "appid": api_key, "units": "metric"})
    request = urllib.request.Request(f"{_FORECAST_URL}?{query}")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def get_weather_forecast(location: str) -> dict:
    """Get a short-range weather forecast for `location`, used to decide the
    best shopping window (e.g. moving a trip earlier if rain is expected).

    Returns `status: "ok"` with real forecast entries when a weather
    provider is configured, or `status: "unavailable"` with a human-readable
    `reason` when it isn't configured or the provider call fails.
    """
    if not settings.weather_api_key:
        return {
            "status": "unavailable",
            "location": location,
            "reason": "Weather provider is not configured (set WEATHER_API_KEY).",
            "forecast": [],
        }

    try:
        raw = _fetch_forecast(location, settings.weather_api_key)
    except Exception as exc:  # noqa: BLE001 - any provider failure is "unavailable", not a crash
        return {
            "status": "unavailable",
            "location": location,
            "reason": f"Weather provider request failed: {exc}",
            "forecast": [],
        }

    entries = raw.get("list", [])
    forecast = [
        {
            "at": entry.get("dt_txt"),
            "summary": (entry.get("weather") or [{}])[0].get("description"),
            "temperature_c": (entry.get("main") or {}).get("temp"),
            "precipitation_probability": entry.get("pop"),
        }
        for entry in entries[:8]
    ]
    return {"status": "ok", "location": location, "forecast": forecast}
