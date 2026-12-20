from django.conf import settings
from django.core.mail import send_mail
from django.utils import translation
from django.utils.translation import gettext as _

from apps.users.models import User


def send_otp_email(user: User, code: str) -> None:
    with translation.override(user.language):
        subject = _("Your Taskora confirmation code")
        message = _(
            "Your confirmation code is %(code)s. It expires in %(minutes)d minutes."
        ) % {
            "code": code,
            "minutes": settings.OTP_TTL_SECONDS // 60,
        }
    send_mail(subject, message, settings.DEFAULT_FROM_EMAIL, [user.email])
