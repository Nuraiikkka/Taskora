from collections.abc import Iterable

from django.conf import settings
from django.core.cache import cache

from apps.activity.models import Notification
from apps.core.cache import invalidate


def _unread_key(user_id: int) -> str:
    return f"user:{user_id}:unread"


def get_unread_count(user_id: int) -> int:
    key = _unread_key(user_id)
    count = cache.get(key)
    if count is None:
        count = Notification.objects.filter(recipient_id=user_id, is_read=False).count()
        cache.set(key, count, settings.UNREAD_CACHE_SECONDS)
    return count


def forget_unread(user_ids: Iterable[int]) -> None:
    invalidate(_unread_key(user_id) for user_id in user_ids)
