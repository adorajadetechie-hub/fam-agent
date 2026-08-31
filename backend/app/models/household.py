"""Household (family) data model.

Members live in a Firestore subcollection, not embedded in the household
document, so they can be added/edited/removed independently (see
`app.repositories.household_repository`). This model represents the
resolved shape (household + its members) once read back by the repository.

Location is manually entered only, on purpose - see `HouseholdLocation`.
Device-location support is a future extension point, not built here.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ._timestamps import utcnow
from .family import FamilyMember


class HouseholdLocation(BaseModel):
    """A manually entered household location.

    `latitude`/`longitude` are reserved for a future device-geolocation
    integration - never populate them with invented coordinates; leave them
    unset until a real location source provides them.
    """

    label: str = Field(default="Home", description="e.g. 'Home'.")
    address_line: str
    city: str
    postal_code: str | None = None
    country: str = "IN"
    latitude: float | None = None
    longitude: float | None = None


class Household(BaseModel):
    """A household/family, the unit Fam Agent plans missions for."""

    id: str
    owner_user_id: str = Field(
        description="Placeholder identity for this milestone - no real auth exists yet."
    )
    location: HouseholdLocation | None = None
    members: list[FamilyMember] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
