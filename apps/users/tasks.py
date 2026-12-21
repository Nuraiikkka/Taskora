from datetime import timedelta
from smtplib import SMTPException

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.users.cache import peek_otp
from apps.users.models import User


@shared_task(
    autoretry_for=(SMTPException, OSError),
    retry_backoff=True,
    retry_kwargs={"max_retries": 5},
)
def send_otp_email_task(user_id: int) -> bool:
    """Deferred: e-mail the confirmation code that is waiting in Redis."""
    user = User.objects.filter(pk=user_id, is_email_verified=False).first()
    code = peek_otp(user_id)
    if user is None or code is None:
        return False
    with translation.override(user.language):
        subject = _("Your Taskora confirmation code")
        message = _(
            "Your confirmation code is %(code)s. It expires in %(minutes)d minutes."
        ) % {"code": code, "minutes": settings.OTP_TTL_SECONDS // 60}
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
    return True


@shared_task
def delete_unverified_users() -> int:
    """Periodic: remove accounts that never confirmed their email."""
    limit = timezone.now() - timedelta(days=settings.UNVERIFIED_USER_DAYS)
    _total, per_model = User.objects.filter(
        is_email_verified=False, is_staff=False, created_at__lt=limit
    ).delete()
    return per_model.get("users.User", 0)
