from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.core.cache import invalidate


def _active_key(project_id: int) -> str:
    return f"project:{project_id}:active-sprint"


def get_active_sprint(project_id: int) -> dict[str, Any] | None:
    return cache.get(_active_key(project_id))


def set_active_sprint(project_id: int, data: dict[str, Any]) -> None:
    cache.set(_active_key(project_id), data, settings.ACTIVE_SPRINT_CACHE_SECONDS)


def forget_active_sprint(project_id: int) -> None:
    invalidate([_active_key(project_id)])
