from celery.schedules import crontab

SCHEDULE = {
    "sprints-notify-ending": {
        "task": "apps.sprints.tasks.notify_ending_sprints",
        "schedule": crontab(hour=9, minute=30),
    },
}
