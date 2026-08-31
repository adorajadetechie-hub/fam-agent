"""Unit tests for the domain models - mandatory field coverage and health
'N/A' defaults."""

from __future__ import annotations

from app.models.family import FamilyMember
from app.models.mission import ItemImportance, Mission, MissionState, RequiredItem


def test_family_member_health_fields_default_to_na():
    member = FamilyMember(label="Kutty", age=8, gender="Female")
    assert member.temporary_illness == "N/A"
    assert member.allergies == ["N/A"]
    assert member.medical_conditions == ["N/A"]
    assert member.medicine_reminders == ["N/A"]


def test_family_member_id_unset_until_persisted():
    member = FamilyMember(label="Appa", age=66, gender="Male")
    assert member.id is None


def test_family_member_food_fields_default_safely_for_old_stored_profiles():
    """A Firestore document saved before diet_type/preferred_cuisines/
    foods_to_avoid existed lacks those keys entirely - the repository reads
    it back via FamilyMember(**data), so construction without them must
    still succeed with sensible defaults, not raise."""
    old_stored_shape = {
        "label": "Amma",
        "age": 62,
        "gender": "Female",
        "likes": ["Filter coffee"],
        "dislikes": [],
        "food_preferences": ["Low spice"],
        "temporary_illness": "N/A",
        "allergies": ["N/A"],
        "medical_conditions": ["N/A"],
        "medicine_reminders": ["N/A"],
    }
    member = FamilyMember(**old_stored_shape)
    assert member.diet_type is None
    assert member.preferred_cuisines == []
    assert member.foods_to_avoid == []
    # Old fields are untouched by the new ones existing.
    assert member.food_preferences == ["Low spice"]


def test_family_member_accepts_the_new_structured_food_fields():
    member = FamilyMember(
        label="Kutty",
        age=10,
        gender="Female",
        diet_type="Non-Vegetarian",
        preferred_cuisines=["South Indian", "Indian"],
        likes=["Dosa", "Idli"],
        dislikes=["Very spicy food"],
        foods_to_avoid=["Mushrooms"],
    )
    assert member.diet_type == "Non-Vegetarian"
    assert member.preferred_cuisines == ["South Indian", "Indian"]
    assert member.foods_to_avoid == ["Mushrooms"]


def test_mission_starts_in_created_state_with_zero_cycles():
    mission = Mission(id="m1", household_id="h1", original_goal="Plan groceries")
    assert mission.state == MissionState.CREATED
    assert mission.cycle_count == 0
    assert mission.required_items == []


def test_required_item_importance_defaults_to_important():
    item = RequiredItem(name="Milk")
    assert item.importance == ItemImportance.IMPORTANT
