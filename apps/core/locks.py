import time
from collections.abc import Iterator
from contextlib import contextmanager
from uuid import uuid4

from django.conf import settings
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import APIException


class ResourceBusy(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = _("The resource is being changed by another request. Try again.")
    default_code = "resource_busy"


@contextmanager
def redis_lock(
    name: str, timeout: int | None = None, wait: float | None = None
) -> Iterator[None]:
    """Cross-process lock: `cache.add` is atomic, the token protects against
    releasing a lock that already expired and was taken by someone else."""
    key = f"lock:{name}"
    token = uuid4().hex
    timeout = timeout or settings.LOCK_TIMEOUT_SECONDS
    wait = settings.LOCK_WAIT_SECONDS if wait is None else wait
    deadline = time.monotonic() + wait
    while not cache.add(key, token, timeout):
        if time.monotonic() >= deadline:
            raise ResourceBusy()
        time.sleep(0.05)
    try:
        yield
    finally:
        if cache.get(key) == token:
            cache.delete(key)
