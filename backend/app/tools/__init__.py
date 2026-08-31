"""ADK tool interfaces for the Fam Agent orchestrator.

Each module exposes plain, type-hinted Python functions. ADK wraps these
automatically as FunctionTools when passed into the LlmAgent's `tools=[...]`
list, so no manual FunctionTool wrapping is required.

`family_profile`, `location`, `memory`, and `inventory` are real -
Firestore-backed via `app.repositories`, scoped per household through ADK
session state. `weather`, `store_discovery`, and `route_planning` each
call a real provider when their API key (`WEATHER_API_KEY` /
`PLACES_API_KEY` / `DIRECTIONS_API_KEY`) is configured, and otherwise
report themselves `status: "unavailable"` rather than fabricating data.
`product_guidance` is Firestore-backed (same household-lookup pattern as
`family_profile`) and IS registered on the live agent (see `app.agent`) -
it never decides anything itself, only returns real allergy/dietary
context for Gemini to reason about a specific product the user described
(see its own module docstring for the exact boundaries: no diagnosis, no
automatic purchasing). `shopping_planning` is where Gemini commits its
plan decision each reasoning cycle for the mission runtime to persist.
"""
