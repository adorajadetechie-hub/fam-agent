"""Validates the contract between Gemini's `propose_mission_plan` tool call
and the deterministic mission runtime.

`app.agent`'s instruction tells Gemini to call `propose_mission_plan` exactly
once per reasoning cycle, and `app.tools.shopping_planning.propose_mission_plan`
writes its arguments into ADK session state for the runtime to read back.
Nothing on that path can *guarantee* the contract held - a truncated
response, a retried tool call, or a malformed argument are all things a live
model call can produce. This module is the single place that turns "did the
agent honor the contract" into a clear, typed answer, so the runtime never
has to guess at a decision it can't trust.
"""

from __future__ import annotations

from pydantic import BaseModel, Field, ValidationError, model_validator

from ..models.mission import RequiredItem, RoutePlan, StoreRecommendation, WeatherDecision


class AgentDecision(BaseModel):
    """The validated shape of one `propose_mission_plan` call.

    A decision must actually decide something: either a `plan_summary` (the
    agent has enough to plan) or a `clarifying_question` (it doesn't, and
    says so). `{}` - or any combination where both are empty/whitespace -
    isn't a real decision, so it's rejected the same way a malformed shape
    is; Python only enforces that *some* content was produced, it never
    supplies or judges the content itself.
    """

    interpreted_requirements: str | None = None
    plan_summary: str | None = None
    budget: float | None = None
    currency: str | None = None
    duration: str | None = None
    required_items: list[RequiredItem] = Field(default_factory=list)
    clarifying_question: str | None = None

    # Tool-derived decision data - see Mission's matching fields in
    # app.models.mission for the "why" (never fabricated, only ever what
    # Gemini actually retrieved this cycle).
    family_constraints: list[str] = Field(default_factory=list)
    inventory_impact: list[str] = Field(default_factory=list)
    weather_decision: WeatherDecision | None = None
    store_recommendations: list[StoreRecommendation] = Field(default_factory=list)
    route_plan: RoutePlan | None = None
    shopping_window: str | None = None
    decision_summary: str | None = None

    @model_validator(mode="after")
    def _require_plan_or_question(self) -> "AgentDecision":
        has_plan = bool(self.plan_summary and self.plan_summary.strip())
        has_question = bool(self.clarifying_question and self.clarifying_question.strip())
        if not has_plan and not has_question:
            raise ValueError(
                "propose_mission_plan must set a non-empty plan_summary or clarifying_question - "
                "an empty decision isn't a real decision."
            )
        return self


class AgentContractViolation(Exception):
    """Raised when a reasoning cycle didn't honor the propose_mission_plan
    contract - zero or multiple calls, or a decision Pydantic can't validate."""


def validate_agent_decision(tool_calls: list[str], decision: dict) -> AgentDecision:
    """Enforce "exactly one propose_mission_plan call with a well-formed
    decision" and return the validated decision, or raise
    `AgentContractViolation` with a human-readable reason."""
    call_count = tool_calls.count("propose_mission_plan")
    if call_count != 1:
        raise AgentContractViolation(
            f"Expected exactly one propose_mission_plan call this cycle, got {call_count}."
        )
    try:
        return AgentDecision.model_validate(decision)
    except ValidationError as exc:
        raise AgentContractViolation(f"propose_mission_plan returned a malformed decision: {exc}") from exc
