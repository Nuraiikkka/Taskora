import csv
import io
from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db.models import Count, Q
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.activity.models import ActivityLog, Verb
from apps.projects.models import Project, ProjectMember, Role
from apps.tasks.models import Status, Task
from apps.users.models import User

EXPORT_HEADER = ["ref", "title", "status", "priority", "assignee", "due_date"]


def build_tasks_csv(project: Project) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(EXPORT_HEADER)
    tasks = project.tasks.select_related("assignee").order_by("number")
    for task in tasks:
        writer.writerow(
            [
                task.ref,
                task.title,
                task.status,
                task.priority,
                task.assignee.email if task.assignee else "",
                task.due_date.isoformat() if task.due_date else "",
            ]
        )
    return buffer.getvalue()


@shared_task(
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_project_export(project_id: int, user_id: int) -> bool:
    """Deferred: build a CSV of all project tasks and e-mail it to the requester."""
    project = Project.objects.filter(pk=project_id).first()
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if project is None or user is None:
        return False
    with translation.override(user.language):
        subject = _("Tasks export: %(project)s") % {"project": project.name}
        body = _("The CSV file with all tasks of %(project)s is attached.") % {
            "project": project.name
        }
    message = EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])
    message.attach(f"{project.key}-tasks.csv", build_tasks_csv(project), "text/csv")
    message.send()
    return True


def _count_by_project(queryset) -> dict[int, int]:
    rows = queryset.values("project_id").annotate(total=Count("id"))
    return {row["project_id"]: row["total"] for row in rows}


@shared_task
def send_weekly_digest() -> int:
    """Periodic: every Monday send owners and managers a summary of the week."""
    now = timezone.now()
    since = now - timedelta(days=7)
    open_tasks = Task.objects.exclude(status=Status.DONE)
    created = _count_by_project(Task.objects.filter(created_at__gte=since))
    opened = _count_by_project(open_tasks)
    overdue = _count_by_project(open_tasks.filter(due_date__lt=now.date()))
    finished = _count_by_project(
        ActivityLog.objects.filter(
            verb=Verb.TASK_STATUS_CHANGED,
            payload__to=Status.DONE,
            created_at__gte=since,
        )
    )
    members = (
        ProjectMember.objects.filter(
            role__in=[Role.OWNER, Role.MANAGER],
            project__is_archived=False,
            user__is_active=True,
            user__is_email_verified=True,
            user__email_notifications=True,
        )
        .filter(Q(project__tasks__isnull=False))
        .select_related("project", "user")
        .distinct()
    )
    lines_by_user: dict[int, tuple[User, list[str]]] = {}
    for member in members:
        project = member.project
        with translation.override(member.user.language):
            line = _(
                "%(project)s: %(created)d new, %(done)d done, "
                "%(open)d open, %(overdue)d overdue"
            ) % {
                "project": project.name,
                "created": created.get(project.id, 0),
                "done": finished.get(project.id, 0),
                "open": opened.get(project.id, 0),
                "overdue": overdue.get(project.id, 0),
            }
        lines_by_user.setdefault(member.user_id, (member.user, []))[1].append(line)
    messages = []
    for user, lines in lines_by_user.values():
        with translation.override(user.language):
            subject = _("Your weekly Taskora digest")
            body = _("Summary for the last 7 days:") + "\n\n" + "\n".join(lines)
        messages.append(
            EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])
        )
    if messages:
        get_connection().send_messages(messages)
    return len(messages)
