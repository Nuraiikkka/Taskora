from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.db.models import Q
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.activity.cache import forget_unread
from apps.activity.models import ActivityLog, Notification
from apps.activity.services import render_message


@shared_task(
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def deliver_notification_emails(activity_id: int) -> int:
    """Deferred: e-mail an activity to everyone who was notified about it."""
    activity = (
        ActivityLog.objects.select_related("actor__profile", "project")
        .filter(pk=activity_id)
        .first()
    )
    if activity is None:
        return 0
    notifications = Notification.objects.filter(
        activity=activity,
        recipient__is_active=True,
        recipient__is_email_verified=True,
        recipient__email_notifications=True,
    ).select_related("recipient")
    messages = []
    for notification in notifications:
        recipient = notification.recipient
        with translation.override(recipient.language):
            text = render_message(activity)
            subject = f"[{activity.project.key}] {text}"
            body = _("%(text)s\n\nProject: %(project)s") % {
                "text": text,
                "project": activity.project.name,
            }
        messages.append(
            EmailMessage(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient.email])
        )
    if messages:
        get_connection().send_messages(messages)
    return len(messages)


@shared_task
def cleanup_old_notifications() -> int:
    """Periodic: drop read notifications after a month and unread after half a year."""
    now = timezone.now()
    old = Notification.objects.filter(
        Q(
            is_read=True,
            read_at__lt=now - timedelta(days=settings.READ_NOTIFICATION_DAYS),
        )
        | Q(
            is_read=False,
            created_at__lt=now - timedelta(days=settings.UNREAD_NOTIFICATION_DAYS),
        )
    )
    unread_owners = set(
        old.filter(is_read=False).values_list("recipient_id", flat=True)
    )
    _total, per_model = old.delete()
    forget_unread(unread_owners)
    return per_model.get("activity.Notification", 0)
