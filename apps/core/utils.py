from typing import Any

from django.conf import settings
from django.db import transaction


def user_full_name(user: Any) -> str:
    profile = getattr(user, "profile", None)
    if profile is None:
        return ""
    return f"{profile.first_name} {profile.last_name}".strip()


def user_brief(user: Any) -> dict[str, Any] | None:
    if user is None:
        return None
    return {"id": user.id, "email": user.email, "full_name": user_full_name(user)}


def enqueue_after_commit(task: Any, *args: Any, countdown: int | None = None) -> None:
    """Queue a Celery task once the surrounding transaction is committed, so the
    worker never runs before the rows it needs are visible."""

    def send() -> None:
        task.apply_async(args=args, countdown=countdown)

    if settings.TASKS_AFTER_COMMIT:
        transaction.on_commit(send)
    else:
        send()
