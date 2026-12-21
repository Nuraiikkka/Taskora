from typing import Any

from django.conf import settings
from django.core.cache import cache

from apps.core.cache import invalidate


def _board_key(project_id: int) -> str:
    return f"project:{project_id}:board"


def get_board(project_id: int) -> dict[str, Any] | None:
    return cache.get(_board_key(project_id))


def set_board(project_id: int, board: dict[str, Any]) -> None:
    cache.set(_board_key(project_id), board, settings.BOARD_CACHE_SECONDS)


def forget_board(project_id: int) -> None:
    invalidate([_board_key(project_id)])
