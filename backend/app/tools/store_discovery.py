"""Nearby store discovery tool.

`find_nearby_stores` calls a real places provider when a provider key is
configured (see `PLACES_API_KEY` in `backend/.env.example`, read via
`app.config.settings`), and otherwise returns a clearly labeled
`status: "unavailable"` response with a reason - never a fabricated store
list or open/closed status. `_fetch_places` is kept as its own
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

_PLACES_URL = "https://maps.googleapis.com/maps/api/place/textsearch/json"


def _fetch_places(location: str, store_type: str, api_key: str) -> dict:
    """Real HTTP call to the configured places provider."""
    query = urllib.parse.urlencode({"query": f"{store_type} near {location}", "key": api_key})
    request = urllib.request.Request(f"{_PLACES_URL}?{query}")
    with urllib.request.urlopen(request, timeout=5) as response:
        return json.loads(response.read().decode("utf-8"))


def find_nearby_stores(location: str, store_type: str) -> dict:
    """Find nearby stores of a given type (e.g. 'pharmacy', 'supermarket',
    'vegetable market') around `location`, including open/closed status
    when the provider reports it.

    Returns `status: "ok"` with real results when a places provider is
    configured, or `status: "unavailable"` with a human-readable `reason`
    when it isn't configured or the provider call fails.
    """
    if not settings.places_api_key:
        return {
            "status": "unavailable",
            "location": location,
            "store_type": store_type,
            "reason": "Places provider is not configured (set PLACES_API_KEY).",
            "stores": [],
        }

    try:
        raw = _fetch_places(location, store_type, settings.places_api_key)
    except Exception as exc:  # noqa: BLE001 - any provider failure is "unavailable", not a crash
        return {
            "status": "unavailable",
            "location": location,
            "store_type": store_type,
            "reason": f"Places provider request failed: {exc}",
            "stores": [],
        }

    results = raw.get("results", [])
    stores = [
        {
            "name": place.get("name"),
            "address": place.get("formatted_address"),
            "open_now": (place.get("opening_hours") or {}).get("open_now"),
            "rating": place.get("rating"),
        }
        for place in results[:10]
    ]
    return {"status": "ok", "location": location, "store_type": store_type, "stores": stores}
