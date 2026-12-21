from django.utils import translation
from django.utils.translation import gettext as _

from apps.core.tasks import send_email_task
from apps.core.utils import enqueue_after_commit
from apps.users.models import User
from apps.users.tasks import send_otp_email_task

WELCOME_DELAY_SECONDS = 30


def queue_otp_email(user: User) -> None:
    """The code itself stays in Redis; the task reads it from there."""
    enqueue_after_commit(send_otp_email_task, user.id)


def queue_welcome_email(user: User) -> None:
    with translation.override(user.language):
        subject = _("Welcome to Taskora")
        message = _("Your email is confirmed. You can now create projects and tasks.")
    enqueue_after_commit(
        send_email_task,
        subject,
        message,
        [user.email],
        countdown=WELCOME_DELAY_SECONDS,
    )
