from collections.abc import Callable
from functools import wraps
from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.response import Response


def require_verified_email(view_method: Callable[..., Response]) -> Callable:
    """Reject requests from users who have not confirmed their email."""

    @wraps(view_method)
    def wrapper(self: Any, request: Any, *args: Any, **kwargs: Any) -> Response:
        if not request.user.is_email_verified:
            return Response(
                {"detail": _("Email is not verified.")},
                status=status.HTTP_403_FORBIDDEN,
            )
        return view_method(self, request, *args, **kwargs)

    return wrapper
