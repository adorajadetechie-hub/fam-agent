"""Application configuration.

Loads from environment variables / a local `.env` file (never committed -
see the repo's root `.gitignore`). `GEMINI_MODEL`, `APP_NAME`,
`WEATHER_API_KEY`, `PLACES_API_KEY`, `DIRECTIONS_API_KEY`,
`FIRESTORE_PROJECT_ID`, `API_AUTH_TOKEN`, and `SCHEDULER_TOKEN` are our
own app knobs, read here. `GOOGLE_API_KEY` / `GOOGLE_GENAI_USE_VERTEXAI` /
`GOOGLE_CLOUD_PROJECT` / `GOOGLE_CLOUD_LOCATION` are consumed directly by
the underlying google-genai client, so loading them into the process
environment (below) is enough - they don't need a dedicated Settings
field.
"""

from __future__ import annotations

from dotenv import load_dotenv
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_model: str = "gemini-3.5-flash"
    app_name: str = "fam_agent"
    # Comma-separated allowed origins for the frontend calling this API
    # across two separate deployments (Cloudflare Workers vs Cloud Run).
    # CORS is not a security boundary on its own - api_auth_token below is
    # what actually gates these routes - but "*" is still worth tightening
    # to the real frontend origin once it's known.
    cors_allow_origins: str = "*"
    # OpenWeather API key for `app.tools.weather`. Unset -> the weather tool
    # reports itself unavailable rather than fabricating a forecast.
    weather_api_key: str | None = None
    # Google Places API key for `app.tools.store_discovery`. Unset -> the
    # store discovery tool reports itself unavailable rather than
    # fabricating stores or open/closed status.
    places_api_key: str | None = None
    # Google Directions API key for `app.tools.route_planning`. Unset -> the
    # route planning tool reports itself unavailable rather than
    # fabricating a stop order or ETA.
    directions_api_key: str | None = None
    # Only needed if Firestore lives in a *different* GCP project than
    # GOOGLE_CLOUD_PROJECT (which Firestore's client library uses by
    # default). Unset -> `app.repositories.firestore_client` lets the
    # client library resolve the project itself (GOOGLE_CLOUD_PROJECT +
    # Application Default Credentials, or the Firestore emulator).
    firestore_project_id: str | None = None
    # Shared token required (via the `X-Fam-Agent-Token: <token>`
    # header) to call the user-facing household/mission API - see
    # `app.api.auth`. Deliberately a separate secret from `scheduler_token`
    # below: this one is for the frontend/end users, that one is
    # backend-to-backend only. Unset -> user-facing routes fail closed
    # (503) instead of running unauthenticated.
    api_auth_token: str | None = None
    # Shared secret required (via the `X-Scheduler-Token` header) to call
    # `POST /v1/missions/weather-check` - that endpoint is a
    # backend-to-backend adapter for real scheduling infrastructure (Cloud
    # Scheduler, a webhook), not a user-facing route. Unset -> the endpoint
    # fails closed (503) instead of running unauthenticated.
    scheduler_token: str | None = None


settings = Settings()
