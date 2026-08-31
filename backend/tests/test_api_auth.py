"""Tests for the public user-facing API shape used by the Cloud Run demo.

The scheduler-only route's separate `X-Scheduler-Token` guard is covered
in `test_mission_routes.py`; household/mission routes are intentionally
public so judges can test the hosted demo without credentials.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.household_repository import get_household_repository
from tests.fakes import InMemoryHouseholdRepository


@pytest.fixture()
def client():
    fake_repo = InMemoryHouseholdRepository()
    app.dependency_overrides[get_household_repository] = lambda: fake_repo
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_user_facing_route_accepts_request_without_api_token(client):
    response = client.post("/v1/households", json={"owner_user_id": "user-1"})

    assert response.status_code == 201
    assert response.json()["owner_user_id"] == "user-1"


def test_user_facing_route_ignores_legacy_api_token_header(client):
    response = client.post(
        "/v1/households",
        json={"owner_user_id": "user-1"},
        headers={"X-Fam-Agent-Token": "anything"},
    )

    assert response.status_code == 201
    assert response.json()["owner_user_id"] == "user-1"
