"""Household REST API - the real Create Family / Profile Management surface
the frontend calls. Nothing here returns a hardcoded household - every
response reads/writes through `HouseholdRepository` (Firestore in
production, per the project's no-dummy-data-in-the-app rule).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from ..models.events import HouseholdEvent, MissionEventType
from ..models.family import FamilyMember
from ..models.household import Household, HouseholdLocation
from ..models.inventory import InventoryItem
from ..repositories.household_repository import (
    HouseholdNotFoundError,
    HouseholdRepository,
    get_household_repository,
)
from ..repositories.inventory_repository import InventoryRepository, get_inventory_repository
from .schemas import AddMemberRequest, CreateHouseholdRequest, UpdateLocationRequest, UpsertInventoryItemRequest

router = APIRouter(prefix="/v1/households", tags=["households"])


@router.post("", response_model=Household, status_code=201)
def create_household(
    body: CreateHouseholdRequest, repo: HouseholdRepository = Depends(get_household_repository)
) -> Household:
    """Create Family, step 1: one household per user for this milestone."""
    if repo.get_household_for_user(body.owner_user_id) is not None:
        raise HTTPException(status_code=409, detail="This user already has a household.")
    household = repo.create_household(body.owner_user_id)
    repo.append_event(
        HouseholdEvent(
            household_id=household.id,
            type=MissionEventType.FAMILY_CREATED,
            summary=f"Household created for user {body.owner_user_id}.",
        )
    )
    return household


@router.get("/{household_id}/events", response_model=list[HouseholdEvent])
def list_household_events(
    household_id: str, repo: HouseholdRepository = Depends(get_household_repository)
) -> list[HouseholdEvent]:
    return repo.list_events(household_id)


@router.get("/by-user/{owner_user_id}", response_model=Household)
def get_household_by_user(
    owner_user_id: str, repo: HouseholdRepository = Depends(get_household_repository)
) -> Household:
    household = repo.get_household_for_user(owner_user_id)
    if household is None:
        raise HTTPException(status_code=404, detail="No household found for this user.")
    return household


@router.get("/{household_id}", response_model=Household)
def get_household(household_id: str, repo: HouseholdRepository = Depends(get_household_repository)) -> Household:
    household = repo.get_household(household_id)
    if household is None:
        raise HTTPException(status_code=404, detail="Household not found.")
    return household


@router.post("/{household_id}/members", response_model=FamilyMember, status_code=201)
def add_member(
    household_id: str, body: AddMemberRequest, repo: HouseholdRepository = Depends(get_household_repository)
) -> FamilyMember:
    try:
        return repo.add_member(household_id, FamilyMember(**body.model_dump(exclude={"id"})))
    except HouseholdNotFoundError:
        raise HTTPException(status_code=404, detail="Household not found.")


@router.patch("/{household_id}/members/{member_id}", response_model=FamilyMember)
def update_member(
    household_id: str,
    member_id: str,
    body: AddMemberRequest,
    repo: HouseholdRepository = Depends(get_household_repository),
) -> FamilyMember:
    return repo.update_member(household_id, member_id, FamilyMember(**body.model_dump(exclude={"id"})))


@router.delete("/{household_id}/members/{member_id}", status_code=204, response_class=Response)
def remove_member(
    household_id: str, member_id: str, repo: HouseholdRepository = Depends(get_household_repository)
) -> Response:
    repo.remove_member(household_id, member_id)
    return Response(status_code=204)


@router.put("/{household_id}/location", response_model=Household)
def update_location(
    household_id: str,
    body: UpdateLocationRequest,
    repo: HouseholdRepository = Depends(get_household_repository),
) -> Household:
    """Manual location entry only, on purpose - see HouseholdLocation."""
    try:
        return repo.update_location(household_id, HouseholdLocation(**body.model_dump()))
    except HouseholdNotFoundError:
        raise HTTPException(status_code=404, detail="Household not found.")


def _require_household(household_id: str, household_repo: HouseholdRepository) -> None:
    """Firestore lets a subcollection exist under a missing parent document,
    so the inventory routes below can't rely on Firestore itself to 404 a
    bad household ID - this is the one place that checks explicitly."""
    if household_repo.get_household(household_id) is None:
        raise HTTPException(status_code=404, detail="Household not found.")


@router.get("/{household_id}/inventory", response_model=list[InventoryItem])
def list_inventory(
    household_id: str,
    repo: InventoryRepository = Depends(get_inventory_repository),
    household_repo: HouseholdRepository = Depends(get_household_repository),
) -> list[InventoryItem]:
    """What `check_inventory` reads for the agent - exposed directly too, so
    the household can see/manage stock without going through a mission."""
    _require_household(household_id, household_repo)
    return repo.list_items(household_id)


@router.put("/{household_id}/inventory", response_model=InventoryItem)
def upsert_inventory_item(
    household_id: str,
    body: UpsertInventoryItemRequest,
    repo: InventoryRepository = Depends(get_inventory_repository),
    household_repo: HouseholdRepository = Depends(get_household_repository),
) -> InventoryItem:
    """Add or update one item, keyed by name - same upsert-by-name behavior
    as the underlying Firestore document ID (see `item_doc_id`)."""
    _require_household(household_id, household_repo)
    return repo.upsert_item(household_id, InventoryItem(**body.model_dump()))


@router.delete("/{household_id}/inventory", status_code=204, response_class=Response)
def remove_inventory_item(
    household_id: str,
    item_name: str = Query(..., min_length=1, description="Item name - user text, so it's a query param, not a path segment (it can contain '/')."),
    repo: InventoryRepository = Depends(get_inventory_repository),
    household_repo: HouseholdRepository = Depends(get_household_repository),
) -> Response:
    _require_household(household_id, household_repo)
    repo.remove_item(household_id, item_name)
    return Response(status_code=204)
