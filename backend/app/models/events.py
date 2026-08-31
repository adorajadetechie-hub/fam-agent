"""Structured, high-level mission and household events for observability.

These are what get logged/persisted to make Fam Agent's autonomy visible
(spec section on observability) - never raw Gemini chain-of-thought, only
concise, human-facing summaries of what happened and why. `MissionEvent` is
scoped to one mission; `HouseholdEvent` covers the (currently one) event
that happens before any mission exists - FAMILY_CREATED - and shares the
same `MissionEventType` enum rather than duplicating it.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from ._timestamps import utcnow


class MissionEventType(str, Enum):
    FAMILY_CREATED = "FAMILY_CREATED"
    MISSION_CREATED = "MISSION_CREATED"
    AGENT_INVOCATION_STARTED = "AGENT_INVOCATION_STARTED"
    TOOL_CALLED = "TOOL_CALLED"
    MISSION_PLANNED = "MISSION_PLANNED"
    MISSION_PAUSED = "MISSION_PAUSED"
    EXTERNAL_OBSERVATION_RECEIVED = "EXTERNAL_OBSERVATION_RECEIVED"
    MISSION_RESUMED = "MISSION_RESUMED"
    REPLAN_REQUESTED = "REPLAN_REQUESTED"
    MISSION_REPLANNED = "MISSION_REPLANNED"
    SHOPPING_STARTED = "SHOPPING_STARTED"
    MISSION_COMPLETED = "MISSION_COMPLETED"
    MISSION_FAILED = "MISSION_FAILED"


class MissionEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    mission_id: str
    type: MissionEventType
    summary: str
    created_at: datetime = Field(default_factory=utcnow)


class HouseholdEvent(BaseModel):
    """Same shape as `MissionEvent`, scoped to a household instead of a
    mission - today this only ever carries FAMILY_CREATED."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    household_id: str
    type: MissionEventType
    summary: str
    created_at: datetime = Field(default_factory=utcnow)
