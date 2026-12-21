from collections.abc import Callable
from functools import wraps
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import Throttled
from rest_framework.request import Request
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


def client_ip(request: Request) -> str:
    if settings.TRUST_X_FORWARDED_FOR:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def default_identity(request: Request) -> str:
    user = request.user
    if user is not None and user.is_authenticated:
        return f"user:{user.pk}"
    return f"ip:{client_ip(request)}"


def ip_and_email_identity(request: Request) -> str:
    email = str(request.data.get("email", "")).strip().lower()
    return f"ip:{client_ip(request)}:{email}"


def _register_hit(key: str, window: int) -> tuple[int, int]:
    """Count a request in a fixed window kept in Redis; return (count, seconds left)."""
    cache.add(key, 0, window)
    try:
        count = cache.incr(key)
    except ValueError:
        cache.set(key, 1, window)
        count = 1
    ttl = getattr(cache, "ttl", None)
    left = ttl(key) if ttl else window
    return count, max(int(left or window), 1)


def rate_limit(
    scope: str, identity: Callable[[Request], str] = default_identity
) -> Callable:
    """Limit how often a view method can be called; answers 429 with Retry-After."""

    def decorator(view_method: Callable[..., Response]) -> Callable:
        @wraps(view_method)
        def wrapper(self: Any, request: Request, *args: Any, **kwargs: Any) -> Response:
            limit, window = settings.RATE_LIMITS[scope]
            count, left = _register_hit(f"rl:{scope}:{identity(request)}", window)
            if count > limit:
                raise Throttled(wait=left)
            return view_method(self, request, *args, **kwargs)

        return wrapper

    return decorator
