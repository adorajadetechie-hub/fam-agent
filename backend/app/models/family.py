"""Family profile data model.

A single household member's profile, and the household as a whole. This is
the schema the `get_family_profile` tool populates from Firestore via
`app.repositories.household_repository`.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class FamilyMember(BaseModel):
    """One member of the household.

    `id` is unset for a member the user is creating in the UI and hasn't
    saved yet; the repository assigns/echoes it once persisted (Firestore
    document ID under `households/{id}/members/{member_id}`).

    Health-related fields (`temporary_illness`, `allergies`,
    `medical_conditions`, `medicine_reminders`) may legitimately be "N/A"
    when there is nothing to report - they stay required fields so the
    orchestrator can always reason about them without missing-key errors.
    """

    id: str | None = Field(default=None, description="Firestore member document ID, set once persisted.")
    label: str = Field(
        ..., description="Nickname or relationship label, e.g. 'Amma', 'Appa', 'Kutty'."
    )
    age: int = Field(..., ge=0, le=120)
    gender: str
    diet_type: str | None = Field(
        default=None,
        description=(
            "Single-select dietary category, e.g. 'Vegetarian', 'Non-Vegetarian', "
            "'Eggetarian', 'Vegan'. Free text so the UI's preset list can grow without "
            "a backend change; None means not yet captured, not 'no restriction'."
        ),
    )
    preferred_cuisines: list[str] = Field(
        default_factory=list,
        description="Cuisines this member enjoys, e.g. 'South Indian', 'Chinese'. Multi-select, free text.",
    )
    likes: list[str] = Field(default_factory=list)
    dislikes: list[str] = Field(default_factory=list)
    foods_to_avoid: list[str] = Field(
        default_factory=list,
        description=(
            "Foods this member strongly prefers not to buy, for preference reasons - "
            "NOT a safety field. Distinct from `allergies`/`medical_conditions`, which "
            "always take priority when both are relevant."
        ),
    )
    food_preferences: list[str] = Field(
        default_factory=list,
        description=(
            "Free-text preference notes not covered by the structured fields above "
            "(diet_type/preferred_cuisines/likes/dislikes/foods_to_avoid). Kept for "
            "backward compatibility with profiles created before those fields existed."
        ),
    )
    temporary_illness: str = Field(
        default="N/A", description="Current short-term illness, or 'N/A'."
    )
    allergies: list[str] = Field(default_factory=lambda: ["N/A"])
    medical_conditions: list[str] = Field(default_factory=lambda: ["N/A"])
    medicine_reminders: list[str] = Field(
        default_factory=lambda: ["N/A"],
        description=(
            "Standing medicine/refill reminders tied to this member, e.g. "
            "'BP tablets - refill every 30 days'."
        ),
    )


class FamilyProfile(BaseModel):
    """The whole household's members, as returned by the family profile tool."""

    members: list[FamilyMember] = Field(default_factory=list)
