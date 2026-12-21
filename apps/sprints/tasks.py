from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.mail import EmailMessage, get_connection
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.projects.models import ProjectMember, Role
from apps.sprints.models import Sprint, SprintStatus, SprintTask


def _managers(project_id: int) -> list[ProjectMember]:
    return list(
        ProjectMember.objects.filter(
            project_id=project_id,
            role__in=[Role.OWNER, Role.MANAGER],
            user__is_active=True,
            user__is_email_verified=True,
            user__email_notifications=True,
        ).select_related("user")
    )


@shared_task(
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 3},
)
def send_sprint_report(sprint_id: int) -> int:
    """Deferred: e-mail managers the result of a sprint that was just closed."""
    sprint = (
        Sprint.objects.select_related("project")
        .filter(pk=sprint_id, status=SprintStatus.CLOSED)
        .first()
    )
    if sprint is None:
        return 0
    entries = SprintTask.objects.filter(sprint=sprint)
    total = entries.count()
    completed = entries.filter(was_completed=True).count()
    messages = []
    for member in _managers(sprint.project_id):
        user = member.user
        with translation.override(user.language):
            subject = _("Sprint report: %(sprint)s") % {"sprint": sprint.name}
            body = _(
                "Sprint %(sprint)s of project %(project)s is closed.\n"
                "Completed %(done)d of %(total)d tasks."
            ) % {
                "sprint": sprint.name,
                "project": sprint.project.name,
                "done": completed,
                "total": total,
            }
        messages.append(
            EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [user.email])
        )
    if messages:
        get_connection().send_messages(messages)
    return len(messages)


@shared_task
def notify_ending_sprints() -> int:
    """Periodic: tell managers and assignees that an active sprint ends tomorrow."""
    today = timezone.localdate()
    tomorrow = today + timedelta(days=1)
    sprints = Sprint.objects.filter(
        status=SprintStatus.ACTIVE, end_date=tomorrow, project__is_archived=False
    ).select_related("project")
    notified = 0
    for sprint in sprints:
        if not cache.add(f"reminder:sprint-ending:{sprint.pk}:{today}", 1, 2 * 86400):
            continue
        assignees = SprintTask.objects.filter(
            sprint=sprint, task__assignee__isnull=False
        ).values_list("task__assignee_id", flat=True)
        managers = ProjectMember.objects.filter(
            project_id=sprint.project_id, role__in=[Role.OWNER, Role.MANAGER]
        ).values_list("user_id", flat=True)
        log_activity(
            sprint.project,
            None,
            Verb.SPRINT_ENDING,
            sprint=sprint,
            notify=set(assignees) | set(managers),
        )
        notified += 1
    return notified
