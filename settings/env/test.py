import tempfile

from settings.base import *  # noqa: F403

DEBUG = False
SECRET_KEY = "test-only-secret-key-with-32-plus-characters"  # noqa: S105
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    },
}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
}

MEDIA_ROOT = tempfile.mkdtemp(prefix="taskora-test-media-")

RATE_LIMITS = {scope: (10**6, 60) for scope in RATE_LIMITS}  # noqa: F405
LOCK_WAIT_SECONDS = 0.2

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
TASKS_AFTER_COMMIT = False
