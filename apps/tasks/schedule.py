from celery.schedules import crontab

SCHEDULE = {
    "tasks-remind-due": {
        "task": "apps.tasks.tasks.remind_due_tasks",
        "schedule": crontab(hour=9, minute=0),
    },
}
