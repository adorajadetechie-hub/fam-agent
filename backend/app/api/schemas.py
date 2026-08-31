"""Thin request bodies for the API layer.

Kept separate from the domain models in `app.models` so the wire format can
evolve independently of what gets persisted - most of these simply mirror a
domain model's fields today, which is fine; they are not required to stay
that way.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..models.family import FamilyMember
from ..models.household import HouseholdLocation
from ..models.inventory import InventoryItem
from ..models.mission import ItemStatus


class CreateHouseholdRequest(BaseModel):
    owner_user_id: str = Field(min_length=1, description="Placeholder identity - no real auth yet.")


class AddMemberRequest(FamilyMember):
    """Same shape as FamilyMember - creating a member IS supplying its fields."""


class UpdateLocationRequest(HouseholdLocation):
    """Same shape as HouseholdLocation."""


class CreateMissionRequest(BaseModel):
    household_id: str = Field(min_length=1)
    goal: str = Field(min_length=1, description="e.g. 'Plan this month's groceries within 20000'.")


class AnswerMissionRequest(BaseModel):
    answer: str = Field(min_length=1)


class ObservationRequest(BaseModel):
    """An external event affecting a mission - e.g. a weather change, a
    store closure, or a product going out of stock. This is the ingestion
    surface a real event source (a scheduled weather check, a webhook, a
    manual report) calls; `simulated` exists only so tests and manual/local
    calls can label a synthetic event, never as something a real caller
    should set."""

    kind: str = Field(min_length=1, description="e.g. 'weather', 'store_closure', 'product_unavailable'.")
    description: str = Field(min_length=1)
    simulated: bool = Field(
        default=False,
        description=(
            "Label a synthetic event for tests/local/manual calls only - see the project's mocking policy. "
            "Real callers should omit this (defaults to False)."
        ),
    )
    idempotency_key: str | None = Field(
        default=None,
        description="Caller-supplied key so retried delivery of the same external event is a safe no-op.",
    )


class UpsertInventoryItemRequest(InventoryItem):
    """Same shape as InventoryItem - adding/updating an item IS supplying its fields."""


class MarkItemStatusRequest(BaseModel):
    """Mark one required item's shopping-progress status. `item_name` is in
    the body (not the URL path) for the same reason inventory item names
    are - a name containing '/' must not be misread as an extra path
    segment."""

    item_name: str = Field(min_length=1)
    status: ItemStatus
