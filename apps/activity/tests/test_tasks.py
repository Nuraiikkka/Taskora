from datetime import timedelta

import pytest
from django.core import mail
from django.utils import timezone

from apps.activity.models import Notification
from apps.activity.tasks import cleanup_old_notifications, deliver_notification_emails
from apps.activity.tests.conftest import api


def assign_task(project, manager, member) -> int:
    response = api(manager).post(
        f"/api/projects/{project.id}/tasks/",
        {"title": "Fix", "assignee_id": member.id},
        format="json",
    )
    return response.data["id"]


@pytest.mark.django_db
def test_notification_is_emailed_to_recipient(project, manager, member):
    assign_task(project, manager, member)
    assert [m.to for m in mail.outbox] == [[member.email]]
    assert mail.outbox[0].subject == "[TSK] manager created TSK-1"
    assert "Project: Taskora" in mail.outbox[0].body


@pytest.mark.django_db
def test_email_respects_opt_out_and_unverified(project, manager, member, other_member):
    member.email_notifications = False
    member.save()
    other_member.is_email_verified = False
    other_member.save()
    task_id = assign_task(project, manager, member)
    api(manager).patch(
        f"/api/tasks/{task_id}/assign/", {"assignee_id": other_member.id}, format="json"
    )
    assert mail.outbox == []
    assert Notification.objects.filter(recipient=member).exists()


@pytest.mark.django_db
def test_deliver_unknown_activity_is_ignored():
    assert deliver_notification_emails.delay(999999).get() == 0


@pytest.mark.django_db
def test_cleanup_removes_only_old_notifications(project, manager, member):
    assign_task(project, manager, member)
    api(manager).post(
        f"/api/projects/{project.id}/tasks/",
        {"title": "Two", "assignee_id": member.id},
        format="json",
    )
    first, second = Notification.objects.filter(recipient=member).order_by("id")
    now = timezone.now()
    Notification.objects.filter(pk=first.pk).update(
        is_read=True, read_at=now - timedelta(days=40)
    )
    Notification.objects.filter(pk=second.pk).update(
        is_read=True, read_at=now - timedelta(days=2)
    )
    assert cleanup_old_notifications.delay().get() == 1
    assert list(Notification.objects.values_list("pk", flat=True)) == [second.pk]


@pytest.mark.django_db
def test_cleanup_removes_ancient_unread_and_resets_counter(project, manager, member):
    from django.core.cache import cache

    assign_task(project, manager, member)
    api(member).get("/api/notifications/unread-count/")
    Notification.objects.update(created_at=timezone.now() - timedelta(days=200))
    assert cleanup_old_notifications.delay().get() == 1
    assert cache.get(f"user:{member.id}:unread") is None
