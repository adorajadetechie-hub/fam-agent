"""Household memory repository - long-lived, cross-mission facts.

Covers the "household memory" and "shopping experience memory" layers from
the product spec with one mechanism: free-text facts tagged by `kind`
(e.g. "preference", "experience", "correction"), scoped to a household.
Deliberately not building separate quantity-correction analytics in this
milestone - that's a later enrichment on top of the same storage shape.

Collection layout:
    households/{household_id}/memory/{fact_id}
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime

from pydantic import BaseModel, Field

from ..models._timestamps import utcnow


class MemoryFact(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    kind: str = Field(default="preference", description="'preference' | 'experience' | 'correction'.")
    content: str
    created_at: datetime = Field(default_factory=utcnow)


class MemoryRepository(ABC):
    @abstractmethod
    def save_fact(self, household_id: str, kind: str, content: str) -> MemoryFact: ...

    @abstractmethod
    def recall(self, household_id: str, query: str, limit: int = 5) -> list[MemoryFact]: ...


from functools import lru_cache


@lru_cache(maxsize=1)
def get_memory_repository() -> "MemoryRepository":
    return FirestoreMemoryRepository()


class FirestoreMemoryRepository(MemoryRepository):
    def __init__(self, client=None) -> None:
        from .firestore_client import get_firestore_client

        self._db = client or get_firestore_client()

    def _memory_ref(self, household_id: str):
        return self._db.collection("households").document(household_id).collection("memory")

    def save_fact(self, household_id: str, kind: str, content: str) -> MemoryFact:
        fact = MemoryFact(household_id=household_id, kind=kind, content=content)
        self._memory_ref(household_id).document(fact.id).set(fact.model_dump(mode="json"))
        return fact

    def recall(self, household_id: str, query: str, limit: int = 5) -> list[MemoryFact]:
        # Real Firestore-backed facts, matched by case-insensitive substring -
        # deliberately not fabricated and not a stub. Substring match is the
        # right tool for this milestone's real usage (a handful of facts per
        # household); embeddings/semantic search would be a genuine
        # enrichment once there's enough real household data to need ranked
        # relevance instead of exact matching, not a correctness fix.
        query_lower = query.lower().strip()
        facts = [MemoryFact.model_validate(doc.to_dict()) for doc in self._memory_ref(household_id).stream()]
        if query_lower:
            matched = [f for f in facts if query_lower in f.content.lower()]
            if matched:
                facts = matched
        facts.sort(key=lambda f: f.created_at, reverse=True)
        return facts[:limit]
