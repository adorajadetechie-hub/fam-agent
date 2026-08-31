# Fam Agent backend

Single-orchestrator Google ADK agent for the Fam Agent hackathon project,
served over FastAPI, backed by Firestore. Decoupled from the Next.js
frontend in `../app` - different language runtime, different deploy target
(this deploys to Cloud Run; the frontend stays on Cloudflare Workers via
vinext). The frontend never calls this service directly from the
browser - it goes through a same-origin server-side proxy
(`app/api/fam-agent/[...path]/route.ts`) that adds the token, so it's
configured via `FAM_AGENT_API_URL`/`FAM_AGENT_API_TOKEN` in the
frontend's own environment, not a browser-visible `NEXT_PUBLIC_`
variable - see "Securing the API" below.

## Architecture

```
User / UI  ->  FastAPI (Cloud Run)  ->  MissionRuntime (deterministic)
                                          |
                                          v
                                    AgentExecutor
                                          |
                                          v
                          Google ADK LlmAgent (single agent) + Gemini
                                          |
                                          v
                    ADK tools -> Firestore (households, missions, memory)
```

- **`app/agent.py`** - the one orchestrator `LlmAgent`. No sub-agents;
  Gemini decides what's missing, what tool to call, whether to replan.
- **`app/models/`** - typed domain models: `Household`/`FamilyMember`
  (mandatory profile fields, health fields default to "N/A"; food
  preferences split into hard constraints - `diet_type`, `foods_to_avoid`
  - and soft signals - `preferred_cuisines`, `likes`, `dislikes` - see
  "Food preferences" below) and `Mission` (goal, plan, required items with
  a per-item shopping `status`, lifecycle state, observations, replanning
  history, approvals, completion result, and the tool-derived decision
  fields Gemini distills each cycle - family constraints, inventory
  impact, weather decision, store recommendations, route plan, shopping
  window, decision summary).
- **`app/repositories/`** - Firestore-backed persistence, each behind an
  abstract base class so tests can swap in an in-memory fake (see
  `tests/fakes.py`) - the app itself always uses the real Firestore classes.
- **`app/runtime/`** - the deterministic mission runtime:
  `mission_runtime.py` owns persistence, lifecycle validation, loop limits,
  and idempotency; `agent_executor.py` is the (also swappable) boundary to
  actually invoking Gemini via ADK; `lifecycle.py` is the legal-transition
  table. This is the "Python enforces the rules, Gemini makes the
  judgment calls" split.
- **`app/api/`** - the REST surface: household CRUD (Create Family) and
  mission creation/answer/observation/approval/shopping
  (start/mark-item-status/complete). Deliberately not a single
  `POST /chat` - see `mission_runtime.py`'s module docstring. Every
  user-facing route requires `X-Fam-Agent-Token: <API_AUTH_TOKEN>`
  (see `app/api/auth.py` and "Securing the API" below); the separate
  scheduler-only `POST /v1/missions/weather-check` keeps its own
  `X-Scheduler-Token` guard instead (see "Scheduled weather checks").
- **`app/tools/`** - the ADK tools. `family_profile`, `location`,
  `memory`, `inventory`, and `product_guidance` are real (Firestore-backed
  where applicable). `weather`, `store_discovery`, and `route_planning`
  each call a real provider (OpenWeather / Google Places / Google
  Directions) when their API key is configured, and otherwise report
  themselves `status: "unavailable"` rather than fabricating a forecast, a
  store list, or a route. `get_product_guidance` answers point-of-purchase
  questions (which pack to buy, whether an ingredient is safe) using real
  household allergy/dietary context plus whatever the user actually said
  about the product - it never decides for the household, never diagnoses
  a medical condition, and never implies a purchase happened (see
  `app/tools/product_guidance.py`).
  `shopping_planning.propose_mission_plan`
  is the hand-off point where Gemini commits its decision each reasoning
  cycle for the runtime to persist - the runtime validates that decision
  against the contract in `app/runtime/agent_decision.py` before applying
  it (exactly one call, well-formed shape) and fails the mission clearly
  if the contract was broken, instead of guessing at what the agent meant.

## No dummy data in the app path

`get_family_profile` reads the real household from Firestore - there is no
hardcoded family anywhere in `app/`. The only mock/fake data in this
project lives in `tests/fakes.py` and is never imported by `app/`.
Observation ingestion (`POST /v1/missions/{id}/observations`) is a generic
external-event API - real event sources (a scheduled weather check, a
store-status webhook) never set `simulated`, which defaults to `false`;
the flag exists only so tests and manual/local calls can label a synthetic
event, and `idempotency_key` lets a caller retry delivery safely without
triggering a duplicate replan.

## Setup

    cd backend
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env   # fill in GOOGLE_API_KEY (or the Vertex AI vars) + API_AUTH_TOKEN

For Firestore locally, either point `GOOGLE_CLOUD_PROJECT` at a real
project (Application Default Credentials), or run the Firestore emulator
and set `FIRESTORE_EMULATOR_HOST=localhost:8080` - see `.env.example`.

## Run locally

    uvicorn app.main:app --reload

Try it:

    # These calls all hit user-facing routes, so they need the
    # API token header - see "Securing the API" below. It's omitted
    # from step 4, which uses a separate scheduler-only secret instead.

    # 1. Create a household and a member
    curl -X POST localhost:8000/v1/households \
      -H 'content-type: application/json' -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>' \
      -d '{"owner_user_id": "user-123"}'
    # diet_type/preferred_cuisines/foods_to_avoid are optional structured
    # food-preference fields (see app/models/family.py) - old profiles
    # created before they existed still load fine with empty defaults.
    curl -X POST localhost:8000/v1/households/<household_id>/members \
      -H 'content-type: application/json' -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>' \
      -d '{"label": "Amma", "age": 62, "gender": "Female", "diet_type": "Vegetarian",
           "preferred_cuisines": ["South Indian"], "likes": [], "dislikes": [],
           "foods_to_avoid": [], "food_preferences": [], "temporary_illness": "N/A",
           "allergies": ["N/A"], "medical_conditions": ["N/A"], "medicine_reminders": ["N/A"]}'

    # 2. Start a mission from a goal
    curl -X POST localhost:8000/v1/missions \
      -H 'content-type: application/json' -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>' \
      -d '{"household_id": "<household_id>", "goal": "Plan this month'"'"'s groceries within 20000"}'

    # 3. Post an external observation event and watch the agent replan.
    # This curl call is for local testing only, standing in for what a real
    # deployment would send from a scheduled weather check or a
    # store-status webhook - the app itself never calls this on its own.
    curl -X POST localhost:8000/v1/missions/<mission_id>/observations \
      -H 'content-type: application/json' -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>' \
      -d '{"kind": "weather", "description": "Heavy rain forecast"}'

    # 4. Or trigger the real weather-check adapter directly (see "Scheduled
    # weather checks" below). It calls the real OpenWeather provider for
    # every active mission and only posts an observation from real data.
    # Requires SCHEDULER_TOKEN to be set in .env, and the same value sent
    # back as the X-Scheduler-Token header - this is a backend-to-backend
    # route, not something the frontend ever calls, and it deliberately
    # does NOT take the API token header from steps 1-3.
    curl -X POST localhost:8000/v1/missions/weather-check -H 'X-Scheduler-Token: <SCHEDULER_TOKEN value>'

## Shopping lifecycle

Once a mission reaches MONITORING, three more user-facing routes drive it
through the rest of a real shopping trip - all real, mechanical state
transitions in `MissionRuntime` (see `app/runtime/mission_runtime.py`),
never a fabricated status:

    # 5. Start shopping (MONITORING -> SHOPPING_ACTIVE)
    curl -X POST localhost:8000/v1/missions/<mission_id>/shopping/start \
      -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>'

    # 6. Mark a required item's status while shopping. "unavailable" feeds
    # into the same generic observation/replanning mechanism as step 3/4
    # above - Python routes the event, Gemini decides whether it matters.
    curl -X POST localhost:8000/v1/missions/<mission_id>/shopping/items \
      -H 'content-type: application/json' -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>' \
      -d '{"item_name": "Milk", "status": "completed"}'

    # 7. Finish shopping (SHOPPING_ACTIVE -> COMPLETED). Aggregates the real
    # item statuses set in step 6 into a factual completion summary.
    curl -X POST localhost:8000/v1/missions/<mission_id>/complete \
      -H 'X-Fam-Agent-Token: <API_AUTH_TOKEN value>'

## Tests

    pip install -r requirements-dev.txt
    pytest

`tests/test_lifecycle.py`, `tests/test_models.py`,
`tests/test_mission_runtime.py`, `tests/test_memory.py`, and
`tests/test_product_guidance.py` need only `pytest` + this project's own
code (no live Gemini/Firestore) - they cover the deterministic runtime loop
(understand -> plan -> monitor -> observe -> replan -> shop -> complete)
end to end using `tests/fakes.py`, including the agent decision contract
(missing call, duplicate call, malformed decision - see
`test_mission_runtime.py`) and the memory/product-guidance tools directly.
`tests/test_household_routes.py` (including the real inventory endpoints)
and `test_mission_routes.py` additionally need `fastapi`/`httpx` and
exercise the real API layer the same way.

## Known gaps / deliberate scope cuts for this milestone

- `get_weather_forecast`, `find_nearby_stores`, and `plan_route` call a
  real provider (OpenWeather / Google Places / Google Directions) when
  their API key is configured, and report themselves `status:
  "unavailable"` otherwise - no fabricated forecasts, store lists, or
  routes. `check_inventory` is real (Firestore-backed via
  `app/repositories/inventory_repository.py`).
- One household per `owner_user_id`, no real per-user authentication - a
  random per-browser ID stands in for a logged-in user (see
  `app/lib/identity.ts` on the frontend). The `API_AUTH_TOKEN` shared
  secret (see "Securing the API" below) stops the API being wide open
  to the internet, but it is one secret for every visitor, not per-user
  login/sessions - real auth (e.g. Firebase Auth) is still a gap.
- `InMemorySessionService` backs ADK's per-cycle reasoning session; it does
  not need to survive restarts because it's genuinely ephemeral (a fresh
  session per reasoning cycle) - all durable state lives in Firestore via
  `MissionRepository`/`HouseholdRepository`.
- `POST /v1/missions/weather-check` (see "Scheduled weather checks" below)
  is a real, token-protected adapter, but nothing calls it on a schedule
  yet - deploying a Cloud Scheduler job (or a Pub/Sub push subscription)
  against it is the remaining wiring; the endpoint and the runtime logic
  it calls are already real.
- `SHOPPING_ACTIVE` is fully wired: `POST /v1/missions/{id}/shopping/start`,
  `POST /v1/missions/{id}/shopping/items`, and
  `POST /v1/missions/{id}/complete` drive a mission from MONITORING
  through shopping to COMPLETED, with an item marked unavailable feeding
  into the same generic replanning mechanism as any other observation (see
  "Shopping lifecycle" below). `WAITING_FOR_APPROVAL` is still modeled and
  enforced by the lifecycle guard but nothing currently drives a mission
  into it - there's no real purchasing/approval-triggering tool yet,
  correctly out of scope for this milestone.

## Securing the API

Every household/mission route (everything under `/v1/households` and
`/v1/missions` except `POST /v1/missions/weather-check`, which has its
own separate guard below) requires an `X-Fam-Agent-Token: <token>`
header matching `API_AUTH_TOKEN` (see `app/api/auth.py`).

- `API_AUTH_TOKEN` unset entirely -> every user-facing route fails
  closed with `503`, rather than running unauthenticated.
- Missing or wrong `X-Fam-Agent-Token` header once a token is configured ->
  `401`.
- `GET /healthz` is deliberately excluded - infrastructure health checks
  (Cloud Run, uptime monitors) need to reach it without a secret.
- The frontend calls its same-origin `/api/fam-agent/...` proxy, which
  sends this token to the backend as `X-Fam-Agent-Token`. Keep the token
  in the frontend host's server-side `FAM_AGENT_API_TOKEN` env var, not a
  browser-visible `NEXT_PUBLIC_` variable. There's no login system yet
  (see "Known gaps" above); a future increment that adds real user
  accounts should replace this shared secret with per-user auth rather
  than layering more secrets on top of it.

## Scheduled weather checks

`POST /v1/missions/weather-check` is backend-to-backend only, never called
by the frontend, and generates no fake weather - it checks the real
provider for each active mission and only ingests an observation from
real data (see `MissionRuntime.check_weather_for_active_missions`).

- Protected by a shared secret: set `SCHEDULER_TOKEN` in the environment,
  and every call must send it back as the `X-Scheduler-Token` header.
  Missing or wrong -> `403`. `SCHEDULER_TOKEN` unset entirely -> `503`
  (fails closed rather than running unauthenticated).
- Call it periodically from real infrastructure, e.g. a Cloud Scheduler
  HTTP job:
  - Method: `POST`
  - URL: `https://<cloud-run-url>/v1/missions/weather-check`
  - Header: `X-Scheduler-Token: <the SCHEDULER_TOKEN value>`
  - Schedule: every 30-60 minutes is reasonable; adjust to taste.
- Keep `SCHEDULER_TOKEN` out of any frontend env var - it belongs only to
  the scheduler/webhook caller and this backend's own environment.
- Creating the real job, once the backend is deployed and
  `SCHEDULER_TOKEN` is set on it (placeholders below - never put a real
  secret value directly on the command line in a shared shell history;
  pull it from a secret manager or a local env var instead):

      gcloud scheduler jobs create http fam-agent-weather-check \
        --location=us-central1 \
        --schedule="*/30 * * * *" \
        --uri="https://<cloud-run-url>/v1/missions/weather-check" \
        --http-method=POST \
        --headers="X-Scheduler-Token=<the SCHEDULER_TOKEN value>"

  `--schedule` is a standard cron expression (this example: every 30
  minutes); adjust to taste. `--location` should match the Cloud
  Scheduler region you want the job to live in - it does not need to
  match the Cloud Run service's region.

## Deploy to Cloud Run

`--allow-unauthenticated` below means Cloud Run itself doesn't gate
requests (Cloud Run's own IAM auth would block the frontend and Cloud
Scheduler too, which isn't what we want) - the app-level guards
(`API_AUTH_TOKEN`, `SCHEDULER_TOKEN`) are what actually protect it, so
both must be set to real generated secrets before this is reachable from
the internet:

    gcloud run deploy fam-agent-backend \
      --source . \
      --region us-central1 \
      --allow-unauthenticated \
      --set-env-vars GEMINI_MODEL=gemini-3.5-flash,GOOGLE_GENAI_USE_VERTEXAI=true,GOOGLE_CLOUD_PROJECT=<project>,GOOGLE_CLOUD_LOCATION=us-central1,CORS_ALLOW_ORIGINS=<frontend origin>,API_AUTH_TOKEN=<generate a secret>,SCHEDULER_TOKEN=<generate a secret>

Grant the Cloud Run service's runtime service account Firestore access
(`roles/datastore.user`) in the target project.

### Which secrets need to be set where

See `backend/.env.example` for the full, authoritative list with
explanations - this is the short version of what must be configured on
the Cloud Run service itself (never committed; prefer
`--set-secrets` against Secret Manager over `--set-env-vars` for the
actual generated secret values in a real deployment):

- **Required for Gemini**: `GOOGLE_GENAI_USE_VERTEXAI=true` +
  `GOOGLE_CLOUD_PROJECT` + `GOOGLE_CLOUD_LOCATION` (recommended on Cloud
  Run), or `GOOGLE_API_KEY` as the simpler alternative.
- **Required for the app's own guards**: `API_AUTH_TOKEN` (user-facing
  routes) and `SCHEDULER_TOKEN` (the weather-check adapter) - see
  "Securing the API" and "Scheduled weather checks" above. Leaving
  either unset does not disable auth, it fails those routes closed.
- **Required for Firestore**: nothing extra on Cloud Run -
  `GOOGLE_CLOUD_PROJECT` + the runtime service account's Application
  Default Credentials are enough. Set `FIRESTORE_PROJECT_ID` only if
  Firestore should live in a different project than
  `GOOGLE_CLOUD_PROJECT`. `FIRESTORE_EMULATOR_HOST` is local-only - never
  set it on Cloud Run.
- **Optional, real-or-unavailable tools**: `WEATHER_API_KEY`,
  `PLACES_API_KEY`, `DIRECTIONS_API_KEY` - each tool honestly reports
  itself unavailable if its key is left unset, so these can be added
  incrementally without breaking anything.
- **Frontend (Cloudflare Workers, not Cloud Run)**:
  `FAM_AGENT_API_URL` pointing at this Cloud Run service, and
  `FAM_AGENT_API_TOKEN` set to the same value as this service's
  `API_AUTH_TOKEN`.
