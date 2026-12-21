from datetime import date
from typing import Any

from django.db import transaction
from django.db.models import (
    Case,
    Count,
    Exists,
    IntegerField,
    Max,
    OuterRef,
    Q,
    QuerySet,
    Value,
    When,
)

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.core.locks import redis_lock
from apps.projects.models import Project, ProjectMember
from apps.tasks.models import Attachment, Comment, Label, Priority, Status, Task

PRIORITY_RANK = Case(
    When(priority=Priority.LOW, then=Value(1)),
    When(priority=Priority.MEDIUM, then=Value(2)),
    When(priority=Priority.HIGH, then=Value(3)),
    When(priority=Priority.CRITICAL, then=Value(4)),
    output_field=IntegerField(),
)


def visible_tasks(user: Any) -> QuerySet[Task]:
    """Tasks from projects where the user is a member, ready for serializing."""
    membership = ProjectMember.objects.filter(project=OuterRef("project"), user=user)
    return (
        Task.objects.filter(Exists(membership))
        .select_related("project", "assignee__profile", "reporter__profile")
        .prefetch_related("labels")
        .annotate(
            comments_count=Count("comments", distinct=True),
            attachments_count=Count("attachments", distinct=True),
        )
        .order_by("-created_at", "-id")
    )


def apply_task_filters(
    queryset: QuerySet[Task], params: dict[str, Any], user: Any
) -> QuerySet[Task]:
    if search := params.get("search"):
        condition = Q(title__icontains=search) | Q(description__icontains=search)
        key, _, number = search.rpartition("-")
        if key and number.isdigit():
            condition |= Q(project__key__iexact=key, number=int(number))
        queryset = queryset.filter(condition)
    if statuses := params.get("status"):
        queryset = queryset.filter(status__in=statuses)
    if priorities := params.get("priority"):
        queryset = queryset.filter(priority__in=priorities)
    if (assignee := params.get("assignee")) is not None:
        if assignee == "me":
            queryset = queryset.filter(assignee=user)
        elif assignee == "none":
            queryset = queryset.filter(assignee__isnull=True)
        else:
            queryset = queryset.filter(assignee_id=assignee)
    if label := params.get("label"):
        queryset = queryset.filter(labels__id=label)
    if due_before := params.get("due_before"):
        queryset = queryset.filter(due_date__lte=due_before)
    if due_after := params.get("due_after"):
        queryset = queryset.filter(due_date__gte=due_after)
    if params.get("overdue"):
        queryset = queryset.filter(due_date__lt=date.today()).exclude(
            status=Status.DONE
        )
    ordering = params.get("ordering", "-created_at")
    if ordering.lstrip("-") == "priority":
        rank = PRIORITY_RANK.desc() if ordering.startswith("-") else PRIORITY_RANK.asc()
        return queryset.order_by(rank, "-created_at")
    return queryset.order_by(ordering, "-id")


def create_task(project: Project, reporter: Any, data: dict[str, Any]) -> Task:
    """Numbers are allocated under a Redis lock so two requests never share one."""
    with redis_lock(f"project:{project.pk}:tasks"):
        return _create_task(project, reporter, data)


@transaction.atomic
def _create_task(project: Project, reporter: Any, data: dict[str, Any]) -> Task:
    Project.objects.select_for_update().get(pk=project.pk)
    last_number = Task.objects.filter(project=project).aggregate(m=Max("number"))["m"]
    labels = data.pop("labels", [])
    task = Task.objects.create(
        project=project, number=(last_number or 0) + 1, reporter=reporter, **data
    )
    task.labels.set(labels)
    log_activity(
        project,
        reporter,
        Verb.TASK_CREATED,
        task=task,
        notify=[task.assignee_id],
    )
    return task


def _membership_of(path: str, user: Any) -> Exists:
    return Exists(ProjectMember.objects.filter(project=OuterRef(path), user=user))


def visible_comments(user: Any) -> QuerySet[Comment]:
    return Comment.objects.filter(_membership_of("task__project", user)).select_related(
        "author__profile", "task__project"
    )


def visible_attachments(user: Any) -> QuerySet[Attachment]:
    return Attachment.objects.filter(
        _membership_of("task__project", user)
    ).select_related("uploaded_by__profile", "task__project")


def visible_labels(user: Any) -> QuerySet[Label]:
    return Label.objects.filter(_membership_of("project", user)).select_related(
        "project"
    )
