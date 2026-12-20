import pytest

from apps.activity.models import ActivityLog, Notification
from apps.activity.tests.conftest import api


def tasks_url(project) -> str:
    return f"/api/projects/{project.id}/tasks/"


@pytest.mark.django_db
def test_task_changes_are_logged(project, member, manager, other_member):
    created = api(member).post(
        tasks_url(project),
        {"title": "Login bug", "assignee_id": other_member.id},
        format="json",
    )
    task_id = created.data["id"]
    api(manager).patch(
        f"/api/tasks/{task_id}/",
        {"title": "Login bug v2", "priority": "high"},
        format="json",
    )
    api(manager).patch(f"/api/tasks/{task_id}/", {"priority": "high"}, format="json")
    api(other_member).patch(
        f"/api/tasks/{task_id}/status/", {"status": "in_progress"}, format="json"
    )
    api(manager).patch(
        f"/api/tasks/{task_id}/assign/", {"assignee_id": member.id}, format="json"
    )
    api(member).post(
        f"/api/tasks/{task_id}/comments/", {"body": "On it"}, format="json"
    )

    verbs = list(
        ActivityLog.objects.filter(task_id=task_id)
        .order_by("id")
        .values_list("verb", flat=True)
    )
    assert verbs == [
        "task.created",
        "task.updated",
        "task.status_changed",
        "task.assigned",
        "comment.added",
    ]
    updated = ActivityLog.objects.get(task_id=task_id, verb="task.updated")
    assert set(updated.payload["changes"]) == {"title", "priority"}
    assert updated.actor == manager


@pytest.mark.django_db
def test_history_endpoints(project, member, outsider, other_member):
    task_id = (
        api(member).post(tasks_url(project), {"title": "A"}, format="json").data["id"]
    )
    history = api(other_member).get(f"/api/tasks/{task_id}/history/")
    assert history.status_code == 200
    assert history.data["results"][0]["message"].endswith("created TSK-1")
    assert api(outsider).get(f"/api/tasks/{task_id}/history/").status_code == 404

    feed = api(other_member).get(
        f"/api/projects/{project.id}/activity/?verb=task.created"
    )
    assert feed.data["count"] == 1
    assert (
        api(other_member)
        .get(f"/api/projects/{project.id}/activity/?verb=bad")
        .status_code
        == 400
    )
    assert api(outsider).get(f"/api/projects/{project.id}/activity/").status_code == 404


@pytest.mark.django_db
def test_deleted_task_stays_in_history(project, member, manager):
    task_id = (
        api(member)
        .post(tasks_url(project), {"title": "Temp"}, format="json")
        .data["id"]
    )
    api(manager).delete(f"/api/tasks/{task_id}/")
    feed = api(member).get(f"/api/projects/{project.id}/activity/").data["results"]
    assert feed[0]["verb"] == "task.deleted"
    assert feed[0]["payload"]["task_ref"] == "TSK-1"
    assert feed[1]["task"] is None


@pytest.mark.django_db
def test_notifications_flow(project, member, manager, other_member):
    task_id = (
        api(manager)
        .post(
            tasks_url(project),
            {"title": "Fix", "assignee_id": member.id},
            format="json",
        )
        .data["id"]
    )
    api(other_member).post(
        f"/api/tasks/{task_id}/comments/", {"body": "Hi"}, format="json"
    )

    assert api(manager).get("/api/notifications/unread-count/").data == {"count": 1}
    assert api(member).get("/api/notifications/unread-count/").data == {"count": 2}
    assert api(other_member).get("/api/notifications/unread-count/").data == {
        "count": 0
    }

    listing = api(member).get("/api/notifications/?is_read=false")
    assert listing.data["count"] == 2
    first_id = listing.data["results"][0]["id"]
    assert "commented on TSK-1" in listing.data["results"][0]["activity"]["message"]

    assert (
        api(other_member)
        .post(f"/api/notifications/{first_id}/read/", {}, format="json")
        .status_code
        == 404
    )
    read = api(member).post(f"/api/notifications/{first_id}/read/", {}, format="json")
    assert read.data["is_read"] is True
    assert api(member).get("/api/notifications/unread-count/").data == {"count": 1}
    assert api(member).post("/api/notifications/read-all/", {}, format="json").data == {
        "updated": 1
    }
    assert api(member).get("/api/notifications/?is_read=false").data["count"] == 0
    assert api(member).delete(f"/api/notifications/{first_id}/").status_code == 204
    assert api(member).get("/api/notifications/").data["count"] == 1


@pytest.mark.django_db
def test_actor_is_not_notified(project, member):
    api(member).post(
        tasks_url(project), {"title": "Mine", "assignee_id": member.id}, format="json"
    )
    assert Notification.objects.filter(recipient=member).count() == 0


@pytest.mark.django_db
def test_member_added_notifies_user(project, owner, outsider):
    api(owner).post(
        f"/api/projects/{project.id}/members/", {"email": outsider.email}, format="json"
    )
    notification = Notification.objects.get(recipient=outsider)
    assert notification.activity.verb == "member.added"


@pytest.mark.django_db
def test_unread_count_is_cached_and_reset(project, member, manager):
    from django.core.cache import cache

    assert api(member).get("/api/notifications/unread-count/").data == {"count": 0}
    assert cache.get(f"user:{member.id}:unread") == 0

    api(manager).post(
        tasks_url(project), {"title": "Fix", "assignee_id": member.id}, format="json"
    )
    assert cache.get(f"user:{member.id}:unread") is None
    assert api(member).get("/api/notifications/unread-count/").data == {"count": 1}
    assert cache.get(f"user:{member.id}:unread") == 1

    notification = Notification.objects.get(recipient=member)
    api(member).post(f"/api/notifications/{notification.id}/read/", {}, format="json")
    assert api(member).get("/api/notifications/unread-count/").data == {"count": 0}
