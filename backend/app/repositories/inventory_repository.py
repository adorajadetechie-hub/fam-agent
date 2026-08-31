"""Household inventory repository - Firestore-backed persistence for
pantry and medicine-cabinet stock levels.

Collection layout:
    households/{household_id}/inventory/{item_id}  -> one InventoryItem per
    doc, keyed by a slug of the item's own name so upserting the same item
    twice updates it in place instead of creating duplicates.

This is what turns `check_inventory` (see `app.tools.inventory`) from a
permanent `not_implemented` stub into a real answer - same repository
pattern as `household_repository.py`/`memory_repository.py`.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from urllib.parse import quote

from ..models.inventory import InventoryItem

_WHITESPACE_RE = re.compile(r"\s+")


class InventoryRepository(ABC):
    @abstractmethod
    def list_items(self, household_id: str) -> list[InventoryItem]: ...

    @abstractmethod
    def upsert_item(self, household_id: str, item: InventoryItem) -> InventoryItem: ...

    @abstractmethod
    def remove_item(self, household_id: str, item_name: str) -> None: ...


def item_doc_id(name: str) -> str:
    """Firestore-safe document ID derived from an item's name.

    Firestore document IDs can't contain a literal '/' (that reads as a
    nested path) and have other reserved-pattern restrictions, so a raw
    name isn't always safe to use directly. Normalize whitespace/case first
    for a stable, readable ID for ordinary names ("BP  Tablets" and
    "bp tablets" collide on purpose - they're the same item), then
    percent-encode anything that isn't alphanumeric or a hyphen so a name
    with '/' or other punctuation can never produce an invalid or
    unexpectedly-colliding document ID.
    """
    normalized = _WHITESPACE_RE.sub(" ", name).strip().lower().replace(" ", "-")
    return quote(normalized, safe="-") or "unnamed-item"


from functools import lru_cache


@lru_cache(maxsize=1)
def get_inventory_repository() -> "InventoryRepository":
    return FirestoreInventoryRepository()


class FirestoreInventoryRepository(InventoryRepository):
    def __init__(self, client=None) -> None:
        from .firestore_client import get_firestore_client

        self._db = client or get_firestore_client()

    def _inventory_ref(self, household_id: str):
        return self._db.collection("households").document(household_id).collection("inventory")

    def list_items(self, household_id: str) -> list[InventoryItem]:
        return [InventoryItem.model_validate(doc.to_dict()) for doc in self._inventory_ref(household_id).stream()]

    def upsert_item(self, household_id: str, item: InventoryItem) -> InventoryItem:
        self._inventory_ref(household_id).document(item_doc_id(item.name)).set(item.model_dump(mode="json"))
        return item

    def remove_item(self, household_id: str, item_name: str) -> None:
        self._inventory_ref(household_id).document(item_doc_id(item_name)).delete()
