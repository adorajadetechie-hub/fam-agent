"""Multi-stop route planning tool.

`plan_route` calls a real routing provider (Google Directions API, with
waypoint optimization) when `DIRECTIONS_API_KEY` is configured (see
`backend/.env.example`, read via `app.config.settings`), and otherwise
returns a clearly labeled `status: "unavailable"` response with a reason -
never a fabricated stop order or ETA. `_fetch_route` is kept as its own
module-level function purely so tests can substitute it and exercise both
code paths without making a real network call (see the project's mocking
policy).
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request

from ..config import settings

_DIRECTIONS_URL = "https://maps.googleapis.com/maps/api/directions/json"


def _fetch_route(origin: str, stops: list[str], api_key: str) -> dict:
    """Real HTTP call to the configured routing provider - a round trip
    from and back to `origin`, letting the provider optimize stop order."""
    waypoints = "optimize:true|" + "|".join(stops)
    query = urllib.parse.urlencode(
        {"origin": origin, "destination": origin, "waypoints": waypoints, "key": api_key}
    )
    request = urllib.request.Request(f"{_DIRECTIONS_URL}?{query}")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def plan_route(origin: str, stops: list[str]) -> dict:
    """Order `stops` into an efficient round trip from and back to
    `origin`, and estimate total travel time between them.

    Returns `status: "ok"` with the provider's optimized stop order and a
    real ETA (in minutes) when a routing provider is configured, or
    `status: "unavailable"` with a human-readable `reason` when there are
    no stops, the provider isn't configured, or the provider call fails.
    """
    if not stops:
        return {
            "status": "unavailable",
            "origin": origin,
            "reason": "No stops given.",
            "ordered_stops": [],
            "eta_minutes": None,
        }

    if not settings.directions_api_key:
        return {
            "status": "unavailable",
            "origin": origin,
            "reason": "Routing provider is not configured (set DIRECTIONS_API_KEY).",
            "ordered_stops": [],
            "eta_minutes": None,
        }

    try:
        raw = _fetch_route(origin, stops, settings.directions_api_key)
    except Exception as exc:  # noqa: BLE001 - any provider failure is "unavailable", not a crash
        return {
            "status": "unavailable",
            "origin": origin,
            "reason": f"Routing provider request failed: {exc}",
            "ordered_stops": [],
            "eta_minutes": None,
        }

    routes = raw.get("routes") or []
    if not routes:
        return {
            "status": "unavailable",
            "origin": origin,
            "reason": raw.get("status", "Routing provider returned no route."),
            "ordered_stops": [],
            "eta_minutes": None,
        }

    route = routes[0]
    order = route.get("waypoint_order") or list(range(len(stops)))
    ordered_stops = [stops[i] for i in order]
    legs = route.get("legs") or []
    total_seconds = sum((leg.get("duration") or {}).get("value", 0) for leg in legs)

    return {
        "status": "ok",
        "origin": origin,
        "ordered_stops": ordered_stops,
        "eta_minutes": round(total_seconds / 60) if total_seconds else None,
    }
