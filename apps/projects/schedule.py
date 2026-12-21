from celery.schedules import crontab

SCHEDULE = {
    "projects-weekly-digest": {
        "task": "apps.projects.tasks.send_weekly_digest",
        "schedule": crontab(day_of_week="mon", hour=8, minute=0),
    },
}
