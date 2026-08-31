"""FastAPI entry point for the Fam Agent backend.

Run locally with:
    uvicorn app.main:app --reload

Deploys to Cloud Run as-is (see ../Dockerfile) - Cloud Run injects `PORT`,
which the Dockerfile's CMD already respects.

This is deliberately not a single `POST /chat` endpoint - see
`app.runtime.mission_runtime` for why. The household and mission routers
are the real API surface; missions are durable and independently
resumable, not one-shot chat turns.
"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .api.household_routes import router as household_router
from .api.mission_routes import router as mission_router
from .config import settings

app = FastAPI(title="Fam Agent", version="0.2.0")

_origins = [o.strip() for o in settings.cors_allow_origins.split(",")] if settings.cors_allow_origins else ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(household_router)
app.include_router(mission_router)


@app.get("/healthz")
async def healthz() -> dict:
    # Deliberately outside the API_AUTH_TOKEN guard (see app/api/auth.py) -
    # infrastructure health checks (Cloud Run, uptime monitors) need to
    # reach this without a secret.
    return {"status": "ok"}
