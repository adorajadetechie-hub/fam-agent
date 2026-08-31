"""Tool: household inventory / stock levels.

Firestore-backed via `InventoryRepository`, scoped to the current household
through ADK session state - same pattern as `app.tools.family_profile`,
`app.tools.location`, and `app.tools.memory` (the repository singleton is
imported directly, never carried through session state).
"""

from __future__ import annotations

from google.adk.tools import ToolContext

from ..repositories.inventory_repository import get_inventory_repository


def check_inventory(item_names: list[str] | None = None, *, tool_context: ToolContext) -> dict:
    """Check current stock levels for household items (pantry, medicine, etc.).

    Args:
        item_names: Optional list of specific items to check. If omitted,
            the full inventory snapshot is returned.
    """
    household_id: str = tool_context.state.get("household_id", "unknown")
    items = get_inventory_repository().list_items(household_id)
    if item_names:
        wanted = {name.strip().lower() for name in item_names}
        items = [item for item in items if item.name.strip().lower() in wanted]
    return {
        "status": "ok",
        "household_id": household_id,
        "requested_items": item_names or [],
        "items": [item.model_dump(mode="json") for item in items],
    }
