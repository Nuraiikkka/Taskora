from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.core.mail import send_mail
from django.utils import timezone

HEARTBEAT_KEY = "core:heartbeat"


@shared_task(
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def send_email_task(subject: str, message: str, recipients: list[str]) -> int:
    """Send one plain-text email; retried with growing delays if the server fails."""
    return send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, recipients)


@shared_task
def heartbeat() -> None:
    """Periodic mark that proves celery beat and a worker are alive."""
    cache.set(HEARTBEAT_KEY, timezone.now().isoformat(), timeout=None)
