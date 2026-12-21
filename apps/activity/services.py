from collections.abc import Iterable
from typing import Any

from django.utils.translation import gettext as _

from apps.activity.cache import forget_unread
from apps.activity.models import ActivityLog, Notification, Verb
from apps.core.utils import enqueue_after_commit, user_full_name


def log_activity(
    project: Any,
    actor: Any,
    verb: str,
    *,
    task: Any = None,
    sprint: Any = None,
    payload: dict[str, Any] | None = None,
    notify: Iterable[Any] = (),
) -> ActivityLog:
    """Write a history record and create in-app notifications for the recipients."""
    data = dict(payload or {})
    if task is not None:
        data.setdefault("task_ref", task.ref)
        data.setdefault("task_title", task.title)
    if sprint is not None:
        data.setdefault("sprint_name", sprint.name)
    activity = ActivityLog.objects.create(
        project=project, actor=actor, verb=verb, task=task, sprint=sprint, payload=data
    )
    actor_id = getattr(actor, "id", None)
    recipient_ids = {
        getattr(user, "id", user) for user in notify if user is not None
    } - {actor_id}
    Notification.objects.bulk_create(
        [Notification(recipient_id=pk, activity=activity) for pk in recipient_ids]
    )
    forget_unread(recipient_ids)
    if recipient_ids:
        from apps.activity.tasks import deliver_notification_emails

        enqueue_after_commit(deliver_notification_emails, activity.id)
    return activity


def render_message(activity: ActivityLog) -> str:
    payload = activity.payload
    actor = activity.actor
    values = {
        "actor": (user_full_name(actor) or actor.email) if actor else _("Someone"),
        "task": payload.get("task_ref", ""),
        "sprint": payload.get("sprint_name", ""),
        "old": payload.get("from", ""),
        "new": payload.get("to", ""),
        "member": payload.get("member_email", ""),
    }
    templates = {
        Verb.TASK_CREATED: _("%(actor)s created %(task)s"),
        Verb.TASK_UPDATED: _("%(actor)s updated %(task)s"),
        Verb.TASK_STATUS_CHANGED: _("%(actor)s moved %(task)s from %(old)s to %(new)s"),
        Verb.TASK_ASSIGNED: _("%(actor)s changed the assignee of %(task)s"),
        Verb.TASK_DELETED: _("%(actor)s deleted %(task)s"),
        Verb.COMMENT_ADDED: _("%(actor)s commented on %(task)s"),
        Verb.SPRINT_STARTED: _("%(actor)s started sprint %(sprint)s"),
        Verb.SPRINT_CLOSED: _("%(actor)s closed sprint %(sprint)s"),
        Verb.SPRINT_TASK_ADDED: _("%(actor)s added %(task)s to sprint %(sprint)s"),
        Verb.SPRINT_TASK_REMOVED: _(
            "%(actor)s removed %(task)s from sprint %(sprint)s"
        ),
        Verb.MEMBER_ADDED: _("%(actor)s added %(member)s to the project"),
        Verb.TASK_DUE_SOON: _("%(task)s is due tomorrow"),
        Verb.TASK_OVERDUE: _("%(task)s is overdue"),
        Verb.SPRINT_ENDING: _("Sprint %(sprint)s ends tomorrow"),
    }
    return templates[activity.verb] % values
