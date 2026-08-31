"""Tool: commit this reasoning cycle's mission-plan decision.

This is the hand-off point between Gemini's judgment and Firestore
persistence: the deterministic mission runtime (`app.runtime.mission_runtime`)
never guesses at the plan itself - it reads back whatever this tool wrote
into ADK session state and persists it onto the Mission document. Gemini
decides *what* the plan/requirements/clarifying question should be; Python
decides *that* it gets saved, validated against the lifecycle, and logged.
"""

from __future__ import annotations

import json

from google.adk.tools import ToolContext


def propose_mission_plan(
    interpreted_requirements: str,
    plan_summary: str,
    budget: float | None,
    currency: str,
    duration: str,
    required_items_json: str,
    clarifying_question: str,
    tool_context: ToolContext,
    family_constraints_json: str = "[]",
    inventory_impact_json: str = "[]",
    weather_decision_json: str = "{}",
    store_recommendations_json: str = "[]",
    route_plan_json: str = "{}",
    shopping_window: str = "",
    decision_summary: str = "",
) -> dict:
    """Record your decision for this reasoning cycle about the mission.

    Call this once you have gathered enough context (family profile,
    inventory, location, memory, and any observations) to state what the
    household needs and what the plan is - or to say exactly one thing is
    still missing.

    Args:
        interpreted_requirements: Plain-language restatement of what the
            household actually needs, in your own words.
        plan_summary: A short, human-readable explanation of the current
            plan, or of what changed and why if you are replanning. This is
            shown to the user - state the decision and reason, never your
            internal chain-of-thought.
        budget: Numeric budget when the user gave one or it is already in
            mission context. Pass null if no budget is known.
        currency: Currency code for the budget, e.g. "INR" for ₹. Use the
            mission context/default when a budget exists.
        duration: Plain-language duration/window, e.g. "this week". Use
            "N/A" only when no duration or shopping window is known.
        required_items_json: A JSON array of objects like
            {"name": "Milk", "quantity": "4 liters", "importance": "essential",
            "reason": "household staple"}. "importance" must be one of
            "essential", "important", "optional". Use "[]" if nothing has
            changed about the item list this cycle.
        clarifying_question: A single question to ask the household, ONLY
            if information required for the mission genuinely cannot be
            found via get_family_profile, check_inventory,
            get_user_location, or recall_memory. Pass an empty string if
            nothing is missing - do not ask about information those tools
            can already answer.
        tool_context: injected automatically - never ask the user for this.
        family_constraints_json: A JSON array of short strings summarizing
            ONLY the family constraints relevant to this mission, e.g.
            ["Heart-friendly", "Peanut allergy"]. Base this only on real
            get_family_profile data you actually retrieved - never invent a
            constraint, and never restate full sensitive health detail here
            (this is shown to the household as short chips). Use "[]" if
            you didn't check the family profile this cycle or nothing is
            mission-relevant.
        inventory_impact_json: A JSON array of short strings on how
            existing inventory affects THIS mission, e.g. ["Rice already
            available", "Milk running low"]. Base this only on a real
            check_inventory call this cycle - never dump the full
            inventory, and use "[]" if you didn't check it or nothing is
            relevant.
        weather_decision_json: A JSON object like {"summary": "...",
            "affects_plan": true, "recommended_window": "Saturday, 9-11 AM",
            "reason": "..."} based only on a real get_weather_forecast call
            this cycle. Use "{}" if you didn't check the weather.
        store_recommendations_json: A JSON array of objects like
            {"name": "...", "reason": "...", "distance": "...",
            "hours": "..."} based only on real find_nearby_stores results
            this cycle - never invent a store. Use "[]" if you didn't call
            it or it returned nothing.
        route_plan_json: A JSON object like {"ordered_stops": [...],
            "eta_minutes": 25} based only on a real plan_route result this
            cycle - never invent a route. Use "{}" if you didn't call it or
            it was unavailable.
        shopping_window: The recommended day/time to shop, e.g. "Saturday
            morning", when you've determined one. Empty string otherwise.
        decision_summary: One concise sentence explaining the key reasoning
            behind this cycle's decision (distinct from plan_summary, which
            is the plan itself) - never your internal chain-of-thought.
            Empty string if there's nothing notable to explain.
    """
    def _parse(raw: str, default):
        try:
            value = json.loads(raw) if raw else default
        except (ValueError, TypeError):
            return default
        return value if isinstance(value, type(default)) else default

    items = _parse(required_items_json, [])
    family_constraints = _parse(family_constraints_json, [])
    inventory_impact = _parse(inventory_impact_json, [])
    weather_decision = _parse(weather_decision_json, {})
    store_recommendations = _parse(store_recommendations_json, [])
    route_plan = _parse(route_plan_json, {})

    decision = {
        "interpreted_requirements": interpreted_requirements,
        "plan_summary": plan_summary,
        "budget": budget,
        "currency": currency or None,
        "duration": duration or None,
        "required_items": items,
        "clarifying_question": clarifying_question or None,
        "family_constraints": family_constraints,
        "inventory_impact": inventory_impact,
        "weather_decision": weather_decision or None,
        "store_recommendations": store_recommendations,
        "route_plan": route_plan or None,
        "shopping_window": shopping_window or None,
        "decision_summary": decision_summary or None,
    }
    tool_context.state["mission_plan_decision"] = decision
    return {"status": "recorded", **decision}
