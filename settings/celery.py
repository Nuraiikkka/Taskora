import os

from celery import Celery

from apps.activity.schedule import SCHEDULE as ACTIVITY_SCHEDULE
from apps.core.schedule import SCHEDULE as CORE_SCHEDULE
from apps.projects.schedule import SCHEDULE as PROJECTS_SCHEDULE
from apps.sprints.schedule import SCHEDULE as SPRINTS_SCHEDULE
from apps.tasks.schedule import SCHEDULE as TASKS_SCHEDULE
from apps.users.schedule import SCHEDULE as USERS_SCHEDULE

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings.env.local")

app = Celery("taskora")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
app.conf.beat_schedule = {
    **CORE_SCHEDULE,
    **USERS_SCHEDULE,
    **PROJECTS_SCHEDULE,
    **TASKS_SCHEDULE,
    **SPRINTS_SCHEDULE,
    **ACTIVITY_SCHEDULE,
}
