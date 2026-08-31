"""Mission REST API.

Creating a mission from a free-text goal, answering a clarifying question,
ingesting an external observation that may require replanning, approving a
gated action, reading mission state/events, and a scheduled-adapter
endpoint that lets real infrastructure (a Cloud Scheduler job, a webhook)
trigger a weather check across every active mission. Deliberately not a
`POST /chat` - see the module docstring in `app.runtime.mission_runtime`
for why: the mission is a durable, resumable record, not a single
request/response exchange.

The public demo deployment intentionally leaves user-facing mission routes
unauthenticated so judges can open and test the app without credentials.
`run_weather_check` remains a backend-to-backend adapter gated by its own
`X-Scheduler-Token` secret.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Header, HTTPException

from ..config import settings
from ..dependencies import get_mission_runtime
from ..models.events import MissionEvent
from ..models.mission import Mission
from ..repositories.mission_repository import MissionNotFoundError, MissionRepository, get_mission_repository
from ..runtime.mission_runtime import HouseholdNotFoundForMissionError, MissionRuntime
from .schemas import AnswerMissionRequest, CreateMissionRequest, MarkItemStatusRequest, ObservationRequest

router = APIRouter(prefix="/v1/missions", tags=["missions"])


@router.post("", response_model=Mission, status_code=201)
async def create_mission(
    body: CreateMissionRequest, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    try:
        return await runtime.create_mission(body.household_id, body.goal)
    except HouseholdNotFoundForMissionError:
        raise HTTPException(status_code=404, detail="Household not found - create a household first.")


@router.post("/weather-check", response_model=list[Mission])
async def run_weather_check(
    x_scheduler_token: str | None = Header(default=None, alias="X-Scheduler-Token"),
    runtime: MissionRuntime = Depends(get_mission_runtime),
) -> list[Mission]:
    """Adapter endpoint for real infrastructure (a Cloud Scheduler job, a
    webhook) to trigger a weather check across every mission currently in
    MONITORING or SHOPPING_ACTIVE. Not called by the frontend - this is a
    backend-to-backend integration boundary, gated by its own shared
    `X-Scheduler-Token` header (see `SCHEDULER_TOKEN` in
    `backend/.env.example`) instead of the `API_AUTH_TOKEN` guard on the
    user-facing routes below (see `app/api/auth.py`) - a scheduler/webhook
    caller is not the frontend and should never need the frontend's secret.
    Fails closed (503) if no token is configured, rather than running the
    endpoint unauthenticated. See
    `MissionRuntime.check_weather_for_active_missions` for the "never
    fabricate, never special-case" behavior."""
    if not settings.scheduler_token:
        raise HTTPException(status_code=503, detail="Scheduler token is not configured.")
    if x_scheduler_token != settings.scheduler_token:
        raise HTTPException(status_code=403, detail="Invalid or missing scheduler token.")
    return await runtime.check_weather_for_active_missions()


@router.get("/by-household/{household_id}", response_model=list[Mission])
def list_missions_for_household(
    household_id: str, repo: MissionRepository = Depends(get_mission_repository)
) -> list[Mission]:
    return repo.list_missions_for_household(household_id)


@router.get("/{mission_id}", response_model=Mission)
def get_mission(mission_id: str, repo: MissionRepository = Depends(get_mission_repository)) -> Mission:
    mission = repo.get_mission(mission_id)
    if mission is None:
        raise HTTPException(status_code=404, detail="Mission not found.")
    return mission


@router.get("/{mission_id}/events", response_model=list[MissionEvent])
def list_events(mission_id: str, repo: MissionRepository = Depends(get_mission_repository)) -> list[MissionEvent]:
    return repo.list_events(mission_id)


@router.post("/{mission_id}/answer", response_model=Mission)
async def answer_mission(
    mission_id: str, body: AnswerMissionRequest, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    try:
        return await runtime.submit_answer(mission_id, body.answer)
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{mission_id}/observations", response_model=Mission)
async def ingest_observation(
    mission_id: str, body: ObservationRequest, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    """Ingest an external event for this mission (e.g. from a scheduled
    weather check, a store-status webhook, or a manual report) and let the
    agent decide whether it requires replanning. Deliberately generic, not
    a special-cased 'rain' endpoint. `idempotency_key` lets a caller retry
    delivery safely; when omitted, `kind`+`description` is used instead."""
    try:
        return await runtime.ingest_observation(
            mission_id,
            kind=body.kind,
            description=body.description,
            simulated=body.simulated,
            idempotency_key=body.idempotency_key,
        )
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")


@router.post("/{mission_id}/approve/{approval_id}", response_model=Mission)
async def approve(
    mission_id: str, approval_id: str, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    try:
        return await runtime.approve(mission_id, approval_id)
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{mission_id}/shopping/start", response_model=Mission)
async def start_shopping(
    mission_id: str, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    """User-indicated start of the physical shopping trip: MONITORING -> SHOPPING_ACTIVE."""
    try:
        return await runtime.start_shopping(mission_id)
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{mission_id}/shopping/items", response_model=Mission)
async def mark_item_status(
    mission_id: str, body: MarkItemStatusRequest, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    """Mark one required item completed/unavailable/skipped while shopping is
    active. An unavailable item is routed through the same generic
    observation/replanning mechanism as any other disruption."""
    try:
        return await runtime.mark_item_status(mission_id, body.item_name, body.status)
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.post("/{mission_id}/complete", response_model=Mission)
async def complete_mission(
    mission_id: str, runtime: MissionRuntime = Depends(get_mission_runtime)
) -> Mission:
    """Finish a SHOPPING_ACTIVE mission, producing a concise factual summary
    from real item statuses."""
    try:
        return await runtime.complete_mission(mission_id)
    except MissionNotFoundError:
        raise HTTPException(status_code=404, detail="Mission not found.")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
