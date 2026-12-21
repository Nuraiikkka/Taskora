import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.core.tasks import HEARTBEAT_KEY, heartbeat, send_email_task
from apps.core.utils import enqueue_after_commit
from settings.celery import app

EXPECTED_PERIODIC = {
    "apps.core.tasks.heartbeat",
    "apps.users.tasks.delete_unverified_users",
    "apps.projects.tasks.send_weekly_digest",
    "apps.tasks.tasks.remind_due_tasks",
    "apps.sprints.tasks.notify_ending_sprints",
    "apps.activity.tasks.cleanup_old_notifications",
}
EXPECTED_DEFERRED = {
    "apps.core.tasks.send_email_task",
    "apps.users.tasks.send_otp_email_task",
    "apps.projects.tasks.send_project_export",
    "apps.tasks.tasks.delete_attachment_file",
    "apps.sprints.tasks.send_sprint_report",
    "apps.activity.tasks.deliver_notification_emails",
}


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def test_every_app_has_periodic_and_deferred_task():
    app.loader.import_default_modules()
    scheduled = {entry["task"] for entry in app.conf.beat_schedule.values()}
    assert scheduled == EXPECTED_PERIODIC
    assert (EXPECTED_PERIODIC | EXPECTED_DEFERRED) <= set(app.tasks)
    apps_with_periodic = {name.split(".")[1] for name in scheduled}
    apps_with_deferred = {name.split(".")[1] for name in EXPECTED_DEFERRED}
    everything = {"core", "users", "projects", "tasks", "sprints", "activity"}
    assert apps_with_periodic == everything
    assert apps_with_deferred == everything


def test_send_email_task_sends_mail():
    assert send_email_task.delay("Hi", "Body", ["a@example.com"]).get() == 1
    assert mail.outbox[-1].subject == "Hi"
    assert mail.outbox[-1].to == ["a@example.com"]


@pytest.mark.django_db
def test_enqueue_waits_for_commit(settings, django_capture_on_commit_callbacks):
    settings.TASKS_AFTER_COMMIT = True
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        enqueue_after_commit(send_email_task, "Later", "Body", ["a@example.com"])
    assert mail.outbox == []
    assert len(callbacks) == 1
    callbacks[0]()
    assert mail.outbox[0].subject == "Later"


def test_heartbeat_marks_beat_alive():
    assert cache.get(HEARTBEAT_KEY) is None
    heartbeat.delay().get()
    assert cache.get(HEARTBEAT_KEY) is not None


@pytest.mark.django_db
def test_health_endpoint_reports_beat():
    client = APIClient()
    degraded = client.get("/api/health/")
    assert degraded.status_code == 200
    assert degraded.data["status"] == "degraded"
    assert degraded.data["celery_beat"] == {"alive": False, "age_seconds": None}

    heartbeat.delay().get()
    healthy = client.get("/api/health/")
    assert healthy.data["status"] == "ok"
    assert healthy.data["database"] is True
    assert healthy.data["celery_beat"]["alive"] is True
