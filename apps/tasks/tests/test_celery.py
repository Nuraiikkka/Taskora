from datetime import timedelta

import pytest
from django.core.cache import cache
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.activity.models import Notification
from apps.tasks.models import Task
from apps.tasks.tasks import delete_attachment_file, remind_due_tasks
from apps.tasks.tests.conftest import api


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def make_task(project, number: int, days: int, assignee=None, status="todo") -> Task:
    return Task.objects.create(
        project=project,
        number=number,
        title=f"Task {number}",
        due_date=timezone.localdate() + timedelta(days=days),
        assignee=assignee,
        status=status,
    )


@pytest.mark.django_db
def test_reminders_for_due_tomorrow_and_overdue(project, member, other_member):
    soon = make_task(project, 1, 1, assignee=member)
    late = make_task(project, 2, -1, assignee=other_member)
    make_task(project, 3, 1)
    make_task(project, 4, 1, assignee=member, status="done")
    make_task(project, 5, 5, assignee=member)

    assert remind_due_tasks.delay().get() == 2
    soon_note = Notification.objects.get(recipient=member)
    late_note = Notification.objects.get(recipient=other_member)
    assert soon_note.activity.verb == "task.due_soon"
    assert soon_note.activity.task == soon
    assert late_note.activity.verb == "task.overdue"
    assert late_note.activity.task == late
    assert (
        "is due tomorrow"
        in api(member)
        .get("/api/notifications/")
        .data["results"][0]["activity"]["message"]
    )


@pytest.mark.django_db
def test_reminders_are_sent_once_per_day(project, member):
    make_task(project, 1, 1, assignee=member)
    assert remind_due_tasks.delay().get() == 1
    assert remind_due_tasks.delay().get() == 0
    assert Notification.objects.filter(recipient=member).count() == 1


@pytest.mark.django_db
def test_no_reminders_for_archived_project(project, member):
    make_task(project, 1, 1, assignee=member)
    project.is_archived = True
    project.save()
    assert remind_due_tasks.delay().get() == 0


@pytest.mark.django_db
def test_deleting_attachment_removes_file_in_background(member, task_id):
    upload = SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")
    created = api(member).post(
        f"/api/tasks/{task_id}/attachments/", {"file": upload}, format="multipart"
    )
    from apps.tasks.models import Attachment

    name = Attachment.objects.get(pk=created.data["id"]).file.name
    assert default_storage.exists(name)
    assert (
        api(member).delete(f"/api/attachments/{created.data['id']}/").status_code == 204
    )
    assert not default_storage.exists(name)


def test_delete_file_task_ignores_missing_file():
    assert delete_attachment_file.delay("attachments/none.txt").get() is False
    assert delete_attachment_file.delay("").get() is False
