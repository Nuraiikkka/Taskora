from celery.schedules import crontab

SCHEDULE = {
    "activity-cleanup-notifications": {
        "task": "apps.activity.tasks.cleanup_old_notifications",
        "schedule": crontab(hour=4, minute=0),
    },
}
