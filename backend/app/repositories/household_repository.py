"""Household repository - Firestore-backed persistence for households and
their members.

Collection layout:
    households/{household_id}                       -> household doc (owner_user_id, location, timestamps)
    households/{household_id}/members/{member_id}    -> one FamilyMember per doc
    households/{household_id}/events/{event_id}      -> append-only HouseholdEvent log (e.g. FAMILY_CREATED)

Members are a subcollection (not embedded) so they can be added, edited,
and removed independently without rewriting the whole household document.
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod

from ..models._timestamps import utcnow
from ..models.events import HouseholdEvent
from ..models.family import FamilyMember
from ..models.household import Household, HouseholdLocation


class HouseholdNotFoundError(LookupError):
    pass


class HouseholdRepository(ABC):
    """Abstract boundary between the app and household storage.

    Kept abstract so tools/routes/runtime can be unit tested against an
    in-memory fake without a live Firestore connection - production always
    uses `FirestoreHouseholdRepository`.
    """

    @abstractmethod
    def create_household(self, owner_user_id: str) -> Household: ...

    @abstractmethod
    def get_household(self, household_id: str) -> Household | None: ...

    @abstractmethod
    def get_household_for_user(self, owner_user_id: str) -> Household | None: ...

    @abstractmethod
    def add_member(self, household_id: str, member: FamilyMember) -> FamilyMember: ...

    @abstractmethod
    def update_member(self, household_id: str, member_id: str, member: FamilyMember) -> FamilyMember: ...

    @abstractmethod
    def remove_member(self, household_id: str, member_id: str) -> None: ...

    @abstractmethod
    def update_location(self, household_id: str, location: HouseholdLocation) -> Household: ...

    @abstractmethod
    def append_event(self, event: HouseholdEvent) -> HouseholdEvent: ...

    @abstractmethod
    def list_events(self, household_id: str) -> list[HouseholdEvent]: ...


from functools import lru_cache


@lru_cache(maxsize=1)
def get_household_repository() -> "HouseholdRepository":
    return FirestoreHouseholdRepository()


class FirestoreHouseholdRepository(HouseholdRepository):
    def __init__(self, client=None) -> None:
        from .firestore_client import get_firestore_client

        self._db = client or get_firestore_client()

    def _household_ref(self, household_id: str):
        return self._db.collection("households").document(household_id)

    def create_household(self, owner_user_id: str) -> Household:
        household_id = str(uuid.uuid4())
        now = utcnow()
        self._household_ref(household_id).set(
            {"owner_user_id": owner_user_id, "location": None, "created_at": now, "updated_at": now}
        )
        return Household(id=household_id, owner_user_id=owner_user_id, created_at=now, updated_at=now)

    def get_household(self, household_id: str) -> Household | None:
        snap = self._household_ref(household_id).get()
        if not snap.exists:
            return None
        data = snap.to_dict() or {}
        location = HouseholdLocation(**data["location"]) if data.get("location") else None
        return Household(
            id=household_id,
            owner_user_id=data["owner_user_id"],
            location=location,
            members=self._list_members(household_id),
            created_at=data.get("created_at") or utcnow(),
            updated_at=data.get("updated_at") or utcnow(),
        )

    def get_household_for_user(self, owner_user_id: str) -> Household | None:
        query = self._db.collection("households").where("owner_user_id", "==", owner_user_id).limit(1)
        docs = list(query.stream())
        if not docs:
            return None
        return self.get_household(docs[0].id)

    def _list_members(self, household_id: str) -> list[FamilyMember]:
        members_ref = self._household_ref(household_id).collection("members")
        members: list[FamilyMember] = []
        for snap in members_ref.stream():
            data = snap.to_dict() or {}
            data.pop("id", None)
            members.append(FamilyMember(id=snap.id, **data))
        return members

    def add_member(self, household_id: str, member: FamilyMember) -> FamilyMember:
        if self._household_ref(household_id).get().exists is False:
            raise HouseholdNotFoundError(household_id)
        member_id = member.id or str(uuid.uuid4())
        self._household_ref(household_id).collection("members").document(member_id).set(
            member.model_dump(exclude={"id"})
        )
        self._household_ref(household_id).update({"updated_at": utcnow()})
        return member.model_copy(update={"id": member_id})

    def update_member(self, household_id: str, member_id: str, member: FamilyMember) -> FamilyMember:
        self._household_ref(household_id).collection("members").document(member_id).set(
            member.model_dump(exclude={"id"})
        )
        self._household_ref(household_id).update({"updated_at": utcnow()})
        return member.model_copy(update={"id": member_id})

    def remove_member(self, household_id: str, member_id: str) -> None:
        self._household_ref(household_id).collection("members").document(member_id).delete()
        self._household_ref(household_id).update({"updated_at": utcnow()})

    def update_location(self, household_id: str, location: HouseholdLocation) -> Household:
        self._household_ref(household_id).update({"location": location.model_dump(), "updated_at": utcnow()})
        household = self.get_household(household_id)
        if household is None:
            raise HouseholdNotFoundError(household_id)
        return household

    def append_event(self, event: HouseholdEvent) -> HouseholdEvent:
        self._household_ref(event.household_id).collection("events").document(event.id).set(
            event.model_dump(mode="json")
        )
        return event

    def list_events(self, household_id: str) -> list[HouseholdEvent]:
        events_ref = self._household_ref(household_id).collection("events").order_by("created_at")
        return [HouseholdEvent.model_validate(doc.to_dict()) for doc in events_ref.stream()]
