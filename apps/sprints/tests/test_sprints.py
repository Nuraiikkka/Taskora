from datetime import date, timedelta

import pytest

from apps.activity.models import ActivityLog, Notification
from apps.sprints.models import Sprint, SprintTask
from apps.sprints.tests.conftest import api


def sprint_payload(name: str = "Sprint 1") -> dict:
    today = date.today()
    return {
        "name": name,
        "goal": "Ship it",
        "start_date": today.isoformat(),
        "end_date": (today + timedelta(days=14)).isoformat(),
    }


def create_sprint(client, project, name: str = "Sprint 1") -> int:
    response = client.post(
        f"/api/projects/{project.id}/sprints/", sprint_payload(name), format="json"
    )
    assert response.status_code == 201, response.data
    return response.data["id"]


def make_task(client, project, title: str = "Task", **extra) -> int:
    response = client.post(
        f"/api/projects/{project.id}/tasks/", {"title": title, **extra}, format="json"
    )
    assert response.status_code == 201
    return response.data["id"]


@pytest.mark.django_db
def test_create_sprint_permissions_and_validation(project, manager, member):
    url = f"/api/projects/{project.id}/sprints/"
    assert api(member).post(url, sprint_payload(), format="json").status_code == 403
    assert api(manager).post(url, sprint_payload(), format="json").status_code == 201
    assert (
        api(manager).post(url, sprint_payload("sprint 1"), format="json").status_code
        == 400
    )
    bad = sprint_payload("S2") | {
        "end_date": (date.today() - timedelta(days=3)).isoformat()
    }
    assert api(manager).post(url, bad, format="json").status_code == 400


@pytest.mark.django_db
def test_outsider_cannot_see_sprints(project, manager, outsider):
    sprint_id = create_sprint(api(manager), project)
    assert api(outsider).get(f"/api/projects/{project.id}/sprints/").status_code == 404
    assert api(outsider).get(f"/api/sprints/{sprint_id}/").status_code == 404


@pytest.mark.django_db
def test_list_filter_and_detail_stats(project, manager, member):
    sprint_id = create_sprint(api(manager), project)
    task_id = make_task(api(member), project)
    api(manager).post(
        f"/api/sprints/{sprint_id}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    listing = api(member).get(f"/api/projects/{project.id}/sprints/?status=planned")
    assert listing.data["count"] == 1
    assert listing.data["results"][0]["tasks_count"] == 1
    assert (
        api(member)
        .get(f"/api/projects/{project.id}/sprints/?status=active")
        .data["count"]
        == 0
    )
    detail = api(member).get(f"/api/sprints/{sprint_id}/")
    assert detail.data["completion_percent"] == 0


@pytest.mark.django_db
def test_add_and_remove_tasks(project, manager, member, outsider):
    sprint_id = create_sprint(api(manager), project)
    task_id = make_task(api(member), project)
    url = f"/api/sprints/{sprint_id}/tasks/"
    assert (
        api(member).post(url, {"task_ids": [task_id]}, format="json").status_code == 403
    )
    assert api(manager).post(url, {"task_ids": [task_id]}, format="json").data == {
        "added": 1
    }
    assert api(manager).post(url, {"task_ids": [task_id]}, format="json").data == {
        "added": 0
    }
    assert len(api(member).get(url).data) == 1
    assert (
        api(manager).post(url, {"task_ids": [99999]}, format="json").status_code == 400
    )
    second = create_sprint(api(manager), project, "Sprint 2")
    clash = api(manager).post(
        f"/api/sprints/{second}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    assert clash.status_code == 400
    assert api(member).delete(f"{url}{task_id}/").status_code == 403
    assert api(manager).delete(f"{url}{task_id}/").status_code == 204
    assert not SprintTask.objects.exists()


@pytest.mark.django_db
def test_start_rules(project, manager, member):
    sprint_id = create_sprint(api(manager), project)
    start = f"/api/sprints/{sprint_id}/start/"
    assert api(manager).post(start, {}, format="json").status_code == 400
    task_id = make_task(api(member), project)
    api(manager).post(
        f"/api/sprints/{sprint_id}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    assert api(member).post(start, {}, format="json").status_code == 403
    response = api(manager).post(start, {}, format="json")
    assert response.status_code == 200
    assert response.data["status"] == "active"
    assert api(manager).post(start, {}, format="json").status_code == 400
    second = create_sprint(api(manager), project, "Sprint 2")
    other_task = make_task(api(member), project, "Other")
    api(manager).post(
        f"/api/sprints/{second}/tasks/", {"task_ids": [other_task]}, format="json"
    )
    assert (
        api(manager)
        .post(f"/api/sprints/{second}/start/", {}, format="json")
        .status_code
        == 400
    )


@pytest.mark.django_db
def test_close_moves_unfinished_tasks(project, manager, member):
    first = create_sprint(api(manager), project)
    second = create_sprint(api(manager), project, "Sprint 2")
    done_id = make_task(api(member), project, "Done one", assignee_id=member.id)
    open_id = make_task(api(member), project, "Open one")
    api(manager).post(
        f"/api/sprints/{first}/tasks/", {"task_ids": [done_id, open_id]}, format="json"
    )
    api(manager).post(f"/api/sprints/{first}/start/", {}, format="json")
    for step in ("in_progress", "done"):
        api(manager).patch(
            f"/api/tasks/{done_id}/status/", {"status": step}, format="json"
        )
    assert api(member).get(f"/api/sprints/{first}/").data["completion_percent"] == 50

    close = f"/api/sprints/{first}/close/"
    assert (
        api(manager)
        .post(close, {"move_unfinished_to": 99999}, format="json")
        .status_code
        == 400
    )
    response = api(manager).post(close, {"move_unfinished_to": second}, format="json")
    assert response.status_code == 200
    assert response.data["status"] == "closed"

    entries = {
        e.task_id: e.was_completed for e in SprintTask.objects.filter(sprint_id=first)
    }
    assert entries == {done_id: True, open_id: False}
    assert list(
        SprintTask.objects.filter(sprint_id=second).values_list("task_id", flat=True)
    ) == [open_id]
    assert api(member).get(f"/api/sprints/{first}/").data["completion_percent"] == 50
    assert api(manager).post(close, {}, format="json").status_code == 400
    assert (
        api(manager)
        .patch(f"/api/sprints/{first}/", {"name": "New"}, format="json")
        .status_code
        == 400
    )
    assert (
        api(manager).delete(f"/api/sprints/{first}/tasks/{open_id}/").status_code == 400
    )
    assert ActivityLog.objects.filter(verb="sprint.closed", sprint_id=first).exists()


@pytest.mark.django_db
def test_close_rolls_back_when_it_fails(project, manager, member, monkeypatch):
    sprint_id = create_sprint(api(manager), project)
    task_id = make_task(api(member), project)
    api(manager).post(
        f"/api/sprints/{sprint_id}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    api(manager).post(f"/api/sprints/{sprint_id}/start/", {}, format="json")

    def boom(*args, **kwargs):
        raise RuntimeError("crash in the middle")

    monkeypatch.setattr("apps.sprints.services.log_activity", boom)
    client = api(manager)
    client.raise_request_exception = False
    response = client.post(f"/api/sprints/{sprint_id}/close/", {}, format="json")
    assert response.status_code == 500
    sprint = Sprint.objects.get(pk=sprint_id)
    assert sprint.status == "active"
    assert sprint.closed_at is None
    assert SprintTask.objects.get(sprint_id=sprint_id).was_completed is False


@pytest.mark.django_db
def test_delete_only_planned_sprint(project, manager, member):
    sprint_id = create_sprint(api(manager), project)
    assert api(member).delete(f"/api/sprints/{sprint_id}/").status_code == 403
    task_id = make_task(api(member), project)
    api(manager).post(
        f"/api/sprints/{sprint_id}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    api(manager).post(f"/api/sprints/{sprint_id}/start/", {}, format="json")
    assert api(manager).delete(f"/api/sprints/{sprint_id}/").status_code == 400
    other = create_sprint(api(manager), project, "Sprint 2")
    assert api(manager).delete(f"/api/sprints/{other}/").status_code == 204


@pytest.mark.django_db
def test_sprint_start_notifies_assignees(project, manager, member):
    sprint_id = create_sprint(api(manager), project)
    task_id = make_task(api(manager), project, assignee_id=member.id)
    api(manager).post(
        f"/api/sprints/{sprint_id}/tasks/", {"task_ids": [task_id]}, format="json"
    )
    api(manager).post(f"/api/sprints/{sprint_id}/start/", {}, format="json")
    verbs = set(
        Notification.objects.filter(recipient=member).values_list(
            "activity__verb", flat=True
        )
    )
    assert {"sprint.started", "sprint.task_added", "task.created"} <= verbs
