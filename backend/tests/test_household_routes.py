"""Integration tests for the household API.

Exercised through FastAPI's TestClient against the real routes; only the
repository is swapped for an in-memory fake via `dependency_overrides` (see
the project's mocking policy: fakes are fine in tests, never in the app
itself - `app/` always talks to the real `FirestoreHouseholdRepository`).
The `client` fixture configures a real `API_AUTH_TOKEN` and sends it on
every request so these tests exercise the guard's happy path implicitly;
see `tests/test_api_auth.py` for the guard's missing/invalid/unconfigured
cases.

Requires the dev dependencies (`pip install -r requirements-dev.txt`) to
run - this sandbox couldn't install fastapi/pytest to execute these itself
(no package-index network access here); the deterministic logic they cover
is separately verified in test_mission_runtime.py, which *could* run.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.household_repository import get_household_repository
from app.repositories.inventory_repository import get_inventory_repository
from tests.fakes import InMemoryHouseholdRepository, InMemoryInventoryRepository


@pytest.fixture()
def client(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_auth_token", "test-token")
    fake_repo = InMemoryHouseholdRepository()
    fake_inventory = InMemoryInventoryRepository()
    app.dependency_overrides[get_household_repository] = lambda: fake_repo
    app.dependency_overrides[get_inventory_repository] = lambda: fake_inventory
    with TestClient(app) as test_client:
        test_client.headers["X-Fam-Agent-Token"] = "test-token"
        yield test_client
    app.dependency_overrides.clear()


def test_create_household_then_fetch_it(client):
    response = client.post("/v1/households", json={"owner_user_id": "user-1"})
    assert response.status_code == 201
    household = response.json()
    assert household["owner_user_id"] == "user-1"
    assert household["members"] == []

    fetched = client.get(f"/v1/households/{household['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == household["id"]


def test_creating_a_second_household_for_the_same_user_is_rejected(client):
    client.post("/v1/households", json={"owner_user_id": "user-1"})
    second = client.post("/v1/households", json={"owner_user_id": "user-1"})
    assert second.status_code == 409


def test_add_member_supports_na_health_fields(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()
    response = client.post(
        f"/v1/households/{household['id']}/members",
        json={
            "label": "Amma",
            "age": 62,
            "gender": "Female",
            "likes": ["Filter coffee"],
            "dislikes": [],
            "food_preferences": ["Low spice"],
            "temporary_illness": "N/A",
            "allergies": ["N/A"],
            "medical_conditions": ["N/A"],
            "medicine_reminders": ["BP tablets - refill every 30 days"],
        },
    )
    assert response.status_code == 201
    member = response.json()
    assert member["id"] is not None
    assert member["medicine_reminders"] == ["BP tablets - refill every 30 days"]

    fetched = client.get(f"/v1/households/{household['id']}").json()
    assert len(fetched["members"]) == 1


def test_add_member_round_trips_the_new_structured_food_fields(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()
    response = client.post(
        f"/v1/households/{household['id']}/members",
        json={
            "label": "Kutty",
            "age": 10,
            "gender": "Female",
            "diet_type": "Non-Vegetarian",
            "preferred_cuisines": ["South Indian", "Indian"],
            "likes": ["Dosa", "Idli"],
            "dislikes": ["Very spicy food"],
            "foods_to_avoid": ["Mushrooms"],
            "food_preferences": [],
            "temporary_illness": "N/A",
            "allergies": ["N/A"],
            "medical_conditions": ["N/A"],
            "medicine_reminders": ["N/A"],
        },
    )
    assert response.status_code == 201
    member = response.json()
    assert member["diet_type"] == "Non-Vegetarian"
    assert member["preferred_cuisines"] == ["South Indian", "Indian"]
    assert member["foods_to_avoid"] == ["Mushrooms"]

    fetched = client.get(f"/v1/households/{household['id']}").json()
    fetched_member = fetched["members"][0]
    assert fetched_member["diet_type"] == "Non-Vegetarian"
    assert fetched_member["foods_to_avoid"] == ["Mushrooms"]


def test_add_member_without_the_new_food_fields_still_works(client):
    """A client posting the pre-existing shape (no diet_type/
    preferred_cuisines/foods_to_avoid at all) must still succeed - the new
    fields are additive, not required."""
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()
    response = client.post(
        f"/v1/households/{household['id']}/members",
        json={
            "label": "Appa",
            "age": 40,
            "gender": "Male",
            "likes": [],
            "dislikes": [],
            "food_preferences": [],
            "temporary_illness": "N/A",
            "allergies": ["N/A"],
            "medical_conditions": ["N/A"],
            "medicine_reminders": ["N/A"],
        },
    )
    assert response.status_code == 201
    member = response.json()
    assert member["diet_type"] is None
    assert member["preferred_cuisines"] == []
    assert member["foods_to_avoid"] == []


def test_update_location_is_manual_entry_only(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()
    response = client.put(
        f"/v1/households/{household['id']}/location",
        json={"address_line": "12 MG Road", "city": "Chennai"},
    )
    assert response.status_code == 200
    location = response.json()["location"]
    assert location["address_line"] == "12 MG Road"
    assert location["latitude"] is None  # never invented - manual entry only


def test_creating_household_logs_family_created_event(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()
    events = client.get(f"/v1/households/{household['id']}/events").json()
    assert len(events) == 1
    assert events[0]["type"] == "FAMILY_CREATED"
    assert events[0]["household_id"] == household["id"]


def test_inventory_starts_empty_then_upsert_and_remove(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()

    empty = client.get(f"/v1/households/{household['id']}/inventory")
    assert empty.status_code == 200
    assert empty.json() == []

    upserted = client.put(
        f"/v1/households/{household['id']}/inventory",
        json={"name": "Milk", "quantity": "1 liter", "low_stock": True},
    )
    assert upserted.status_code == 200
    assert upserted.json()["name"] == "Milk"
    assert upserted.json()["low_stock"] is True

    listed = client.get(f"/v1/households/{household['id']}/inventory").json()
    assert len(listed) == 1
    assert listed[0]["name"] == "Milk"

    removed = client.delete(f"/v1/households/{household['id']}/inventory", params={"item_name": "Milk"})
    assert removed.status_code == 204

    after_removal = client.get(f"/v1/households/{household['id']}/inventory").json()
    assert after_removal == []


def test_upserting_the_same_item_name_twice_updates_it_in_place(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()

    client.put(
        f"/v1/households/{household['id']}/inventory",
        json={"name": "Rice", "quantity": "5 kg", "low_stock": False},
    )
    client.put(
        f"/v1/households/{household['id']}/inventory",
        json={"name": "Rice", "quantity": "1 kg", "low_stock": True},
    )

    listed = client.get(f"/v1/households/{household['id']}/inventory").json()
    assert len(listed) == 1  # updated in place, not duplicated
    assert listed[0]["quantity"] == "1 kg"
    assert listed[0]["low_stock"] is True


def test_list_inventory_on_unknown_household_is_404(client):
    response = client.get("/v1/households/does-not-exist/inventory")
    assert response.status_code == 404


def test_upsert_inventory_on_unknown_household_is_404(client):
    response = client.put(
        "/v1/households/does-not-exist/inventory",
        json={"name": "Milk", "quantity": "1 liter", "low_stock": False},
    )
    assert response.status_code == 404


def test_remove_inventory_on_unknown_household_is_404(client):
    response = client.delete("/v1/households/does-not-exist/inventory", params={"item_name": "Milk"})
    assert response.status_code == 404


def test_inventory_item_name_with_slash_round_trips_safely(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()

    upserted = client.put(
        f"/v1/households/{household['id']}/inventory",
        json={"name": "Milk/Cream", "quantity": "1 liter"},
    )
    assert upserted.status_code == 200
    assert upserted.json()["name"] == "Milk/Cream"

    listed = client.get(f"/v1/households/{household['id']}/inventory").json()
    assert len(listed) == 1
    assert listed[0]["name"] == "Milk/Cream"

    # The whole point of moving item_name to a query param: a name with '/'
    # deletes cleanly instead of being misread as an extra path segment.
    removed = client.delete(f"/v1/households/{household['id']}/inventory", params={"item_name": "Milk/Cream"})
    assert removed.status_code == 204
    assert client.get(f"/v1/households/{household['id']}/inventory").json() == []


def test_upserting_an_empty_inventory_item_name_is_rejected(client):
    household = client.post("/v1/households", json={"owner_user_id": "user-1"}).json()

    response = client.put(
        f"/v1/households/{household['id']}/inventory",
        json={"name": "   ", "quantity": "1 liter"},
    )
    assert response.status_code == 422
