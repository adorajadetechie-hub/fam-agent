"""Shared-secret guard for the user-facing household/mission API.

Mirrors the `X-Scheduler-Token` guard on `POST /v1/missions/weather-check`
(see `mission_routes.py`) but is a deliberately separate secret:
`API_AUTH_TOKEN` authenticates the frontend/end users calling the
household and mission routes, `SCHEDULER_TOKEN` authenticates
backend-to-backend scheduler/webhook calls to that one adapter endpoint.

A single shared bearer token, not per-user sessions/JWTs, on purpose -
this project has no login system yet (see backend/README.md's "Known
gaps": one household per `owner_user_id`, no real authentication). A
shared secret is the lightweight, honest stopgap: it stops the API being
wide open to the internet without pretending to be real per-user auth.
Because the frontend embeds it via a `NEXT_PUBLIC_...` env var (see
`app/lib/api.ts`), it is visible in the browser bundle to anyone using the
site - it deters casual/automated abuse of the open API, it is not a
substitute for real authentication.

Cloud Run reserves the standard `Authorization` header for Google IAM auth,
so the app-level shared secret uses `X-Fam-Agent-Token` instead. That keeps
public Cloud Run invocations compatible with the lightweight app guard.

`GET /healthz` (see `app.main`) is deliberately excluded - infrastructure
health checks (Cloud Run, uptime monitors) need to reach it without a
secret.
"""

from __future__ import annotations

from fastapi import Header, HTTPException

from ..config import settings


def require_api_token(x_fam_agent_token: str | None = Header(default=None, alias="X-Fam-Agent-Token")) -> None:
    """FastAPI dependency: require `X-Fam-Agent-Token: <API_AUTH_TOKEN>`.

    Fails closed (503) if `API_AUTH_TOKEN` is not configured, rather than
    running these routes unauthenticated - same fail-closed shape as the
    scheduler-token guard. 401 for a missing or wrong header once a token
    is configured.
    """
    if not settings.api_auth_token:
        raise HTTPException(status_code=503, detail="API auth token is not configured.")
    if x_fam_agent_token != settings.api_auth_token:
        raise HTTPException(status_code=401, detail="Missing or invalid X-Fam-Agent-Token header.")
