"""Unit tests for the inventory item model and Firestore doc-ID safety -
pure logic, no Firestore/fastapi needed (see the project's mocking policy:
these need only pydantic, same as test_models.py/test_lifecycle.py)."""

from __future__ import annotations

import pytest

from app.models.inventory import InventoryItem
from app.repositories.inventory_repository import item_doc_id


def test_empty_item_name_is_rejected():
    with pytest.raises(ValueError):
        InventoryItem(name="")


def test_whitespace_only_item_name_is_rejected():
    with pytest.raises(ValueError):
        InventoryItem(name="   ")


def test_item_name_whitespace_is_normalized():
    item = InventoryItem(name="  BP   Tablets  ")
    assert item.name == "BP Tablets"


def test_item_doc_id_normalizes_case_and_spacing():
    assert item_doc_id("Milk") == item_doc_id("milk") == item_doc_id("  milk  ")


def test_item_doc_id_treats_repeated_spaces_consistently():
    assert item_doc_id("BP   Tablets") == item_doc_id("bp tablets")


def test_item_doc_id_is_safe_for_names_with_slashes():
    doc_id = item_doc_id("Milk/Cream")
    assert "/" not in doc_id
    assert doc_id  # non-empty, still usable as a Firestore document ID


def test_item_doc_id_never_returns_empty():
    assert item_doc_id("") == "unnamed-item"
    assert item_doc_id("   ") == "unnamed-item"
