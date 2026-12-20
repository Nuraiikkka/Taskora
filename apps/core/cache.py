from collections.abc import Iterable

from django.core.cache import cache
from django.db import transaction


def invalidate(keys: Iterable[str]) -> None:
    """Delete keys now and again after commit, so a request that read old rows in
    between cannot leave a stale value behind."""
    keys = list(keys)
    if not keys:
        return
    cache.delete_many(keys)
    transaction.on_commit(lambda: cache.delete_many(keys))
