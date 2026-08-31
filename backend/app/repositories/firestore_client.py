"""Lazy singleton Firestore client.

No project ID or credentials are hardcoded - by default the client
resolves them from the standard Google environment: `GOOGLE_CLOUD_PROJECT`
+ Application Default Credentials on Cloud Run, or `FIRESTORE_EMULATOR_HOST`
for local development against the emulator. `FIRESTORE_PROJECT_ID` (see
`app.config.settings`) is an explicit override for the rare case where
Firestore lives in a different GCP project than Vertex AI - passing `None`
through to `firestore.Client(project=...)` is equivalent to omitting the
argument, so leaving it unset changes nothing. See backend/.env.example.
"""

from __future__ import annotations

from functools import lru_cache


@lru_cache(maxsize=1)
def get_firestore_client():
    from google.cloud import firestore

    from ..config import settings

    return firestore.Client(project=settings.firestore_project_id)
