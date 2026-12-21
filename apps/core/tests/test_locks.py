import pytest
from django.core.cache import cache

from apps.core.locks import ResourceBusy, redis_lock


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def test_lock_blocks_second_holder_until_released():
    with redis_lock("demo"):
        with pytest.raises(ResourceBusy):
            with redis_lock("demo", wait=0.1):
                pass
    with redis_lock("demo", wait=0.1):
        pass


def test_different_names_do_not_block_each_other():
    with redis_lock("one"), redis_lock("two", wait=0.1):
        pass


def test_expired_lock_of_someone_else_is_not_released():
    with redis_lock("shared"):
        cache.set("lock:shared", "another-token", 30)
    assert cache.get("lock:shared") == "another-token"


def test_lock_is_released_when_body_fails():
    with pytest.raises(RuntimeError):
        with redis_lock("failing"):
            raise RuntimeError("boom")
    with redis_lock("failing", wait=0.1):
        pass
