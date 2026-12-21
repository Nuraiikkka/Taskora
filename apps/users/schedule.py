from celery.schedules import crontab

SCHEDULE = {
    "users-delete-unverified": {
        "task": "apps.users.tasks.delete_unverified_users",
        "schedule": crontab(hour=3, minute=0),
    },
}
