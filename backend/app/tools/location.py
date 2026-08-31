"""Tool: household location lookup.

Reads the household's manually entered location from Firestore. Never
invents coordinates - if the household hasn't set a location yet, says so
plainly instead of guessing.
"""

from __future__ import annotations

from google.adk.tools import ToolContext

from ..repositories.household_repository import get_household_repository


def get_user_location(tool_context: ToolContext) -> dict:
    """Return the household's saved location (address), used as the
    starting point for store discovery and route planning.
    """
    household_id: str = tool_context.state["household_id"]
    household = get_household_repository().get_household(household_id)
    if household is None or household.location is None:
        return {"status": "not_set", "message": "The household has not saved a location yet."}

    return {"status": "ok", "location": household.location.model_dump()}
