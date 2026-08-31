"""Mission data model.

This is the durable record of one shopping/errand mission - the thing
Firestore persists and the mission runtime (`app.runtime.mission_runtime`)
reads and updates each reasoning cycle. It supersedes the earlier
placeholder `ShoppingMission` from the foundation milestone with the full
field set the product spec requires (goal, plan, actions, observations,
replanning history, approvals, completion result).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

from ._timestamps import utcnow


class MissionPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    URGENT = "urgent"


class MissionState(str, Enum):
    """Deterministic lifecycle - the runtime enforces legal transitions
    (see `app.runtime.lifecycle`); Gemini decides *when* to move, not
    whether the move is legal."""

    CREATED = "created"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    SCHEDULED = "scheduled"
    MONITORING = "monitoring"
    SHOPPING_ACTIVE = "shopping_active"
    REPLANNING = "replanning"
    COMPLETED = "completed"
    WAITING_FOR_USER = "waiting_for_user"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    FAILED = "failed"


class ItemImportance(str, Enum):
    """Per-item classification used for budget reasoning (spec: essential /
    important / optional) - distinct from the mission-level `priority`."""

    ESSENTIAL = "essential"
    IMPORTANT = "important"
    OPTIONAL = "optional"


class ItemStatus(str, Enum):
    """Shopping-progress status for one required item - set by the user
    via the shopping-progress API once a mission reaches SHOPPING_ACTIVE.
    Starts PENDING and is never advanced automatically."""

    PENDING = "pending"
    COMPLETED = "completed"
    UNAVAILABLE = "unavailable"
    SKIPPED = "skipped"


class RequiredItem(BaseModel):
    name: str
    quantity: str = Field(default="N/A", description="Free-text quantity, e.g. '1.5 kg', '4 liters'.")
    reason: str | None = Field(default=None, description="Why this item is needed, e.g. 'BP tablets refill'.")
    importance: ItemImportance = ItemImportance.IMPORTANT
    status: ItemStatus = ItemStatus.PENDING


class MissionAction(BaseModel):
    """One concrete step - a completed reasoning cycle, tool outcome, or
    real-world step. Used for both `completed_actions` and `pending_actions`."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    description: str
    tool_name: str | None = None
    created_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None


class Observation(BaseModel):
    """Something Fam Agent noticed - a weather change, a closed store, a
    forgotten item, etc. - ingested via the mission's external-event API.

    `simulated=True` labels a synthetic observation used only by tests or
    manual/local calls (see the project's mocking policy); real external
    event sources never set it, so it defaults to False.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: str = Field(description="e.g. 'weather', 'store_closure', 'product_unavailable', 'family_request'.")
    description: str
    simulated: bool = False
    idempotency_key: str | None = None
    received_at: datetime = Field(default_factory=utcnow)


class ReplanEvent(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    triggering_observation_id: str | None = None
    reason: str
    summary: str = Field(description="Concise, human-readable explanation - never raw chain-of-thought.")
    created_at: datetime = Field(default_factory=utcnow)


class ApprovalRequirement(BaseModel):
    """A gate Fam Agent must not cross without explicit user approval - e.g.
    a payment or another irreversible action. Not used for read-only
    planning/inspection steps."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    description: str
    approved: bool = False
    approved_at: datetime | None = None


class CompletionResult(BaseModel):
    summary: str
    items_fulfilled: list[str] = Field(default_factory=list)
    items_unfulfilled: list[str] = Field(default_factory=list)
    final_spend: float | None = None


class WeatherDecision(BaseModel):
    """Gemini's distillation of a real `get_weather_forecast` result into
    what actually matters for this mission - never a raw forecast dump,
    and never persisted at all unless the tool was actually called this
    cycle and returned real data."""

    summary: str | None = Field(default=None, description="Short, human-readable weather summary.")
    affects_plan: bool = Field(default=False, description="Whether this weather materially affects the plan.")
    recommended_window: str | None = Field(default=None, description="e.g. 'Saturday, 9-11 AM'.")
    reason: str | None = Field(default=None, description="Why this window/decision, in one line.")


class StoreRecommendation(BaseModel):
    """One store from a real `find_nearby_stores` result - never invented
    when the tool wasn't called or returned no results."""

    name: str
    reason: str | None = Field(default=None, description="Why this store was picked, e.g. 'closest supermarket'.")
    distance: str | None = None
    hours: str | None = None


class RoutePlan(BaseModel):
    """A real `plan_route` result - never invented when the tool wasn't
    called or had no route to give."""

    ordered_stops: list[str] = Field(default_factory=list)
    eta_minutes: int | None = None


class Mission(BaseModel):
    """A single shopping/errand mission for a household."""

    id: str
    household_id: str
    original_goal: str
    interpreted_requirements: str | None = Field(
        default=None, description="Gemini's plain-language restatement of what the household needs."
    )
    pending_question: str | None = Field(
        default=None, description="The single clarifying question currently awaiting a user answer, if any."
    )

    duration: str = "N/A"
    budget: float | None = None
    currency: str = "INR"
    location_context: str = Field(default="N/A", description="Resolved from the household's saved location.")

    required_items: list[RequiredItem] = Field(default_factory=list)
    priority: MissionPriority = MissionPriority.MEDIUM

    state: MissionState = MissionState.CREATED
    current_plan: str | None = None

    completed_actions: list[MissionAction] = Field(default_factory=list)
    pending_actions: list[MissionAction] = Field(default_factory=list)

    observations: list[Observation] = Field(default_factory=list)
    replanning_history: list[ReplanEvent] = Field(default_factory=list)
    approval_requirements: list[ApprovalRequirement] = Field(default_factory=list)

    completion_result: CompletionResult | None = None

    # Tool-derived decision data (product spec: "tool results are being
    # lost" fix) - Gemini's distillation of what it actually retrieved via
    # tools this cycle, persisted so it survives past the single reasoning
    # turn that produced it (see app.runtime.agent_executor's per-cycle
    # session). Every field here is either real tool/Gemini output or
    # left unset - never fabricated placeholder data.
    family_constraints: list[str] = Field(
        default_factory=list,
        description="Concise, mission-relevant family constraints, e.g. 'Heart-friendly', 'Peanut allergy'.",
    )
    inventory_impact: list[str] = Field(
        default_factory=list,
        description="Concise notes on how existing inventory affects this mission, e.g. 'Milk running low'.",
    )
    weather_decision: WeatherDecision | None = None
    store_recommendations: list[StoreRecommendation] = Field(default_factory=list)
    route_plan: RoutePlan | None = None
    shopping_window: str | None = Field(default=None, description="Recommended day/time to shop, e.g. 'Saturday morning'.")
    decision_summary: str | None = Field(
        default=None, description="Concise agent-generated rationale for the current decision - never raw chain-of-thought."
    )

    cycle_count: int = Field(default=0, description="Loop-limit guard - see app.runtime.mission_runtime.")

    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
