"""Tiny shared helper - avoids repeating the tz-aware `datetime.now` call
across every model file that needs a created_at/updated_at default."""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
