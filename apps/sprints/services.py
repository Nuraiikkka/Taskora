from typing import Any

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.core.locks import redis_lock
from apps.core.utils import enqueue_after_commit
from apps.projects.models import ProjectMember
from apps.sprints.models import OPEN_STATUSES, Sprint, SprintStatus, SprintTask
from apps.sprints.tasks import send_sprint_report
from apps.tasks.models import Status, Task


def visible_sprints(user: Any) -> QuerySet[Sprint]:
    """Sprints of the user's projects with task counters."""
    membership = ProjectMember.objects.filter(project=OuterRef("project"), user=user)
    closed = Q(status=SprintStatus.CLOSED)
    return (
        Sprint.objects.filter(Exists(membership))
        .select_related("project")
        .annotate(
            tasks_count=Count("sprint_tasks", distinct=True),
            done_count=Count(
                "sprint_tasks",
                filter=(closed & Q(sprint_tasks__was_completed=True))
                | (~closed & Q(sprint_tasks__task__status=Status.DONE)),
                distinct=True,
            ),
        )
        .order_by("-start_date", "-id")
    )


def _sprint_assignees(sprint: Sprint) -> list[int]:
    return list(
        SprintTask.objects.filter(sprint=sprint, task__assignee__isnull=False)
        .values_list("task__assignee_id", flat=True)
        .distinct()
    )


def tasks_in_open_sprints(tasks: list[Task], exclude: Sprint | None = None) -> set[int]:
    entries = SprintTask.objects.filter(
        task__in=tasks, sprint__status__in=OPEN_STATUSES
    )
    if exclude is not None:
        entries = entries.exclude(sprint=exclude)
    return set(entries.values_list("task_id", flat=True))


@transaction.atomic
def add_tasks(sprint: Sprint, tasks: list[Task], actor: Any) -> list[SprintTask]:
    existing = set(
        SprintTask.objects.filter(sprint=sprint, task__in=tasks).values_list(
            "task_id", flat=True
        )
    )
    entries = []
    for task in tasks:
        if task.id in existing:
            continue
        entries.append(
            SprintTask.objects.create(sprint=sprint, task=task, added_by=actor)
        )
        log_activity(
            sprint.project,
            actor,
            Verb.SPRINT_TASK_ADDED,
            task=task,
            sprint=sprint,
            notify=[task.assignee_id],
        )
    return entries


def delete_sprint(sprint: Sprint) -> None:
    if sprint.status != SprintStatus.PLANNED:
        raise ValidationError(_("Only a planned sprint can be deleted."))
    sprint.delete()


@transaction.atomic
def remove_task(sprint: Sprint, entry: SprintTask, actor: Any) -> None:
    if sprint.status == SprintStatus.CLOSED:
        raise ValidationError(_("Tasks cannot be removed from a closed sprint."))
    task = entry.task
    entry.delete()
    log_activity(
        sprint.project,
        actor,
        Verb.SPRINT_TASK_REMOVED,
        task=task,
        sprint=sprint,
        notify=[task.assignee_id],
    )


def start_sprint(sprint: Sprint, actor: Any) -> Sprint:
    with redis_lock(f"project:{sprint.project_id}:sprints"):
        return _start_sprint(sprint, actor)


@transaction.atomic
def _start_sprint(sprint: Sprint, actor: Any) -> Sprint:
    sprint = Sprint.objects.select_for_update().get(pk=sprint.pk)
    if sprint.status != SprintStatus.PLANNED:
        raise ValidationError(_("Only a planned sprint can be started."))
    if (
        Sprint.objects.filter(project_id=sprint.project_id, status=SprintStatus.ACTIVE)
        .exclude(pk=sprint.pk)
        .exists()
    ):
        raise ValidationError(_("The project already has an active sprint."))
    sprint.status = SprintStatus.ACTIVE
    sprint.started_at = timezone.now()
    sprint.save(update_fields=["status", "started_at", "updated_at"])
    log_activity(
        sprint.project,
        actor,
        Verb.SPRINT_STARTED,
        sprint=sprint,
        notify=_sprint_assignees(sprint),
    )
    return sprint


def close_sprint(sprint: Sprint, actor: Any, move_to: Sprint | None = None) -> Sprint:
    with redis_lock(f"project:{sprint.project_id}:sprints"):
        return _close_sprint(sprint, actor, move_to)


@transaction.atomic
def _close_sprint(sprint: Sprint, actor: Any, move_to: Sprint | None) -> Sprint:
    """Close the sprint in one transaction: snapshot results, carry over leftovers."""
    sprint = Sprint.objects.select_for_update().get(pk=sprint.pk)
    if sprint.status != SprintStatus.ACTIVE:
        raise ValidationError(_("Only an active sprint can be closed."))
    entries = list(SprintTask.objects.filter(sprint=sprint).select_related("task"))
    unfinished = []
    for entry in entries:
        entry.was_completed = entry.task.status == Status.DONE
        if not entry.was_completed:
            unfinished.append(entry.task)
    SprintTask.objects.bulk_update(entries, ["was_completed"])
    if move_to is not None:
        SprintTask.objects.bulk_create(
            [
                SprintTask(sprint=move_to, task=task, added_by=actor)
                for task in unfinished
            ],
            ignore_conflicts=True,
        )
    sprint.status = SprintStatus.CLOSED
    sprint.closed_at = timezone.now()
    sprint.save(update_fields=["status", "closed_at", "updated_at"])
    log_activity(
        sprint.project,
        actor,
        Verb.SPRINT_CLOSED,
        sprint=sprint,
        payload={
            "completed": len(entries) - len(unfinished),
            "unfinished": len(unfinished),
            "moved_to": move_to.name if move_to else None,
        },
        notify=_sprint_assignees(sprint),
    )
    enqueue_after_commit(send_sprint_report, sprint.pk)
    return sprint
