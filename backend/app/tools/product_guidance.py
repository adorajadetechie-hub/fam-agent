"""Tool: point-of-purchase product guidance.

Reads the real household from Firestore via `HouseholdRepository` - same
pattern as `app.tools.family_profile`. This tool never decides anything
itself: it returns real allergy/dietary/preference facts about the
household so Gemini can reason about whatever product(s) the user actually
described (name, expiry date, ingredients, pack size - only what was said,
never invented) and answer in plain language. No medical diagnosis, no
automatic purchasing - see the tool's own docstring for the exact
boundaries Gemini must respect when using this.
"""

from __future__ import annotations

import json

from google.adk.tools import ToolContext

from ..repositories.household_repository import get_household_repository


def _clean(values: list[str]) -> list[str]:
    """Drop the 'N/A' placeholder health fields use for 'nothing to report'
    - Gemini should only see it as an empty list, not a literal 'N/A'."""
    return [v for v in values if v and v.strip().upper() != "N/A"]


def get_product_guidance(
    products_json: str,
    mission_context: str = "",
    visual_description: str = "",
    *,
    tool_context: ToolContext,
) -> dict:
    """Look up real household allergy/dietary context to help answer a
    point-of-purchase product question - e.g. "Pack A expires tomorrow,
    Pack B expires in five days, which milk should I get?" or "this snack
    has peanuts, is it okay for us?".

    This tool does NOT decide anything for you. It returns real,
    Firestore-backed household facts (allergies, medical conditions, diet
    type, foods to avoid, cuisine/likes/dislikes, per member) so you can
    reason about the specific product(s) the user described and answer
    yourself. You must:
      - Never diagnose, treat, or give medical advice - only note when a
        stated ingredient matches a stored allergy/medical condition, and
        suggest confirming with whoever manages that member's health needs.
      - Never place, confirm, or imply an automatic purchase - guidance is
        informational only; the user still decides and buys.
      - Always weigh allergies/medical conditions above preferences
        (foods_to_avoid, dislikes, cuisine) when they point different ways.

    Args:
        products_json: JSON list of the product(s) actually mentioned, each
            as an object with only what the user said, e.g.
            '[{"name": "Milk Pack A", "expiry_date": "2026-09-01"},
              {"name": "Milk Pack B", "expiry_date": "2026-09-05"}]'.
            Never invent an ingredient, expiry date, or price the user
            didn't give you.
        mission_context: Optional - a short note on why this product is
            needed right now (the matching required item, expected
            consumption, quantity already in inventory) drawn from what
            you already know about this mission this cycle. Leave blank
            if nothing relevant applies - never fabricate a need.
        visual_description: Optional - reserved for a future multimodal
            flow (e.g. a label read from an inspected product image).
            Always empty today; pass through only an actual image-derived
            description you were given, never a guess.
    """
    household_id: str = tool_context.state.get("household_id", "unknown")
    household = get_household_repository().get_household(household_id)
    if household is None:
        return {"status": "error", "message": f"No household found for id {household_id}."}

    try:
        parsed = json.loads(products_json) if products_json else []
        products = parsed if isinstance(parsed, list) else [parsed]
    except (json.JSONDecodeError, TypeError):
        products = []

    household_context = [
        {
            "member": member.label,
            "allergies": _clean(member.allergies),
            "medical_conditions": _clean(member.medical_conditions),
            "diet_type": member.diet_type,
            "foods_to_avoid": member.foods_to_avoid,
            "dislikes": member.dislikes,
            "preferred_cuisines": member.preferred_cuisines,
        }
        for member in household.members
    ]

    return {
        "status": "ok",
        "household_context": household_context,
        "products": products,
        "mission_context": mission_context,
        "visual_description": visual_description,
        "guidance_note": (
            "Use this real household context plus what the user told you about "
            "the product(s) to answer. Do not diagnose or give medical advice - "
            "only flag a stated ingredient against a stored allergy/medical "
            "condition. Do not place or confirm a purchase. When a preference "
            "(foods_to_avoid/dislikes/cuisine) and an allergy/medical condition "
            "point different ways, the allergy/medical condition always wins."
        ),
    }
