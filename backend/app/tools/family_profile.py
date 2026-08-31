"""Tool: household family profile lookup.

Reads the real household from Firestore via `HouseholdRepository`. The
household ID comes from ADK session state (set by the mission runtime when
it starts a reasoning cycle) - session state carries only that plain ID,
never a live object; the repository itself is a module-level cached
singleton, imported directly (avoids any household ID guessing by the LLM).
"""

from __future__ import annotations

from google.adk.tools import ToolContext

from ..models import FamilyProfile
from ..repositories.household_repository import get_household_repository


def get_family_profile(tool_context: ToolContext) -> dict:
    """Look up the current household's family profile.

    Returns every member's nickname/relationship label, age, gender, likes,
    dislikes, food preferences, current temporary illness, allergies,
    medical conditions, and medicine reminders, so you can tailor the
    mission around real household needs. Call this whenever you need to
    know who is in the household or their preferences/health needs - do not
    ask the user for information this tool can answer.
    """
    household_id: str = tool_context.state["household_id"]
    household = get_household_repository().get_household(household_id)
    if household is None:
        return {"status": "error", "message": f"No household found for id {household_id}."}

    profile = FamilyProfile(members=household.members)
    return {"status": "ok", **profile.model_dump()}
