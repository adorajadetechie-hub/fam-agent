"""Household inventory item data model.

Backs the real Firestore-backed `check_inventory` tool (see
`app.tools.inventory`) - one item per document under
`households/{household_id}/inventory/{item_id}` (see
`app.repositories.inventory_repository`).
"""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from ._timestamps import utcnow

_WHITESPACE_RE = re.compile(r"\s+")


class InventoryItem(BaseModel):
    """One tracked pantry/medicine-cabinet item for a household."""

    name: str = Field(..., min_length=1, description="e.g. 'Milk', 'BP tablets'.")
    quantity: str = Field(default="N/A", description="Free-text quantity, e.g. '2 liters', '5 tablets left'.")
    low_stock: bool = Field(default=False, description="True when the household should restock this soon.")
    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator("name")
    @classmethod
    def _normalize_name(cls, value: str) -> str:
        """Collapse internal whitespace and trim - also rejects a
        whitespace-only name, which `min_length=1` alone wouldn't catch
        (three spaces satisfies min_length but isn't a real name)."""
        normalized = _WHITESPACE_RE.sub(" ", value).strip()
        if not normalized:
            raise ValueError("Inventory item name cannot be empty or whitespace-only.")
        return normalized
