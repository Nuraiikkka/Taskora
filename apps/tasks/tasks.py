from datetime import timedelta

from celery import shared_task
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.utils import timezone

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.tasks.models import Status, Task


@shared_task
def delete_attachment_file(storage_name: str) -> bool:
    """Deferred: remove the file of a deleted attachment outside the request."""
    if not storage_name or not default_storage.exists(storage_name):
        return False
    default_storage.delete(storage_name)
    return True


def _remind(verb: str, due_date, today) -> int:
    """Notify assignees about open tasks with the given due date (once per day)."""
    tasks = (
        Task.objects.filter(
            due_date=due_date,
            assignee__isnull=False,
            project__is_archived=False,
        )
        .exclude(status=Status.DONE)
        .select_related("project", "assignee")
    )
    sent = 0
    for task in tasks:
        if not cache.add(f"reminder:{verb}:{task.pk}:{today}", 1, 2 * 86400):
            continue
        log_activity(task.project, None, verb, task=task, notify=[task.assignee_id])
        sent += 1
    return sent


@shared_task
def remind_due_tasks() -> int:
    """Periodic: warn about tasks due tomorrow and tasks that became overdue."""
    today = timezone.localdate()
    due_soon = _remind(Verb.TASK_DUE_SOON, today + timedelta(days=1), today)
    overdue = _remind(Verb.TASK_OVERDUE, today - timedelta(days=1), today)
    return due_soon + overdue
