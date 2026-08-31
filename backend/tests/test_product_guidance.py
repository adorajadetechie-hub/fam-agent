"""Tests for the get_product_guidance tool - real household allergy/dietary
context only, never a computed recommendation (see the tool's own
docstring: it must never decide, diagnose, or imply a purchase)."""

from __future__ import annotations

import json

from app.models.family import FamilyMember
from app.tools.product_guidance import get_product_guidance
from tests.fakes import InMemoryHouseholdRepository


class _FakeToolContext:
    """Duck-typed stand-in for google.adk.tools.ToolContext - the tool only
    ever touches `.state`, so a plain object with that attribute is enough
    and keeps this test free of the google-adk dependency."""

    def __init__(self, state: dict):
        self.state = state


def _patch_household_repo(monkeypatch, households: InMemoryHouseholdRepository):
    import app.tools.product_guidance as module

    monkeypatch.setattr(module, "get_household_repository", lambda: households)


def test_returns_error_when_household_is_unknown(monkeypatch):
    households = InMemoryHouseholdRepository()
    _patch_household_repo(monkeypatch, households)

    result = get_product_guidance(
        products_json="[]", tool_context=_FakeToolContext({"household_id": "nope"})
    )

    assert result["status"] == "error"


def test_returns_real_allergy_and_preference_context_never_a_recommendation(monkeypatch):
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    households.add_member(
        household.id,
        FamilyMember(
            label="Kutty",
            age=8,
            gender="female",
            diet_type="Vegetarian",
            preferred_cuisines=["South Indian"],
            dislikes=["Very spicy food"],
            foods_to_avoid=["Mushrooms"],
            allergies=["Peanuts"],
            medical_conditions=["N/A"],
        ),
    )
    _patch_household_repo(monkeypatch, households)

    products = [{"name": "Trail mix", "ingredients": ["peanuts", "raisins"]}]
    result = get_product_guidance(
        products_json=json.dumps(products),
        mission_context="Snack for the week's groceries.",
        tool_context=_FakeToolContext({"household_id": household.id}),
    )

    assert result["status"] == "ok"
    assert result["products"] == products
    assert result["mission_context"] == "Snack for the week's groceries."
    member_context = result["household_context"][0]
    assert member_context["member"] == "Kutty"
    assert member_context["allergies"] == ["Peanuts"]
    # The 'N/A' placeholder must never leak through as a literal value.
    assert member_context["medical_conditions"] == []
    assert member_context["diet_type"] == "Vegetarian"
    assert member_context["foods_to_avoid"] == ["Mushrooms"]
    # The tool must never compute or state a recommendation itself - only
    # factual context plus a fixed reminder of the safety boundaries.
    assert "guidance_note" in result
    for forbidden in ("you should buy", "recommend", "choose pack"):
        assert forbidden not in result["guidance_note"].lower()


def test_malformed_products_json_degrades_to_an_empty_list_rather_than_erroring(monkeypatch):
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    _patch_household_repo(monkeypatch, households)

    result = get_product_guidance(
        products_json="not valid json", tool_context=_FakeToolContext({"household_id": household.id})
    )

    assert result["status"] == "ok"
    assert result["products"] == []


def test_household_with_no_members_returns_empty_context_not_an_error(monkeypatch):
    households = InMemoryHouseholdRepository()
    household = households.create_household("user-1")
    _patch_household_repo(monkeypatch, households)

    result = get_product_guidance(
        products_json="[]", tool_context=_FakeToolContext({"household_id": household.id})
    )

    assert result["status"] == "ok"
    assert result["household_context"] == []
