from datetime import date, timedelta

import pytest
from django.core.cache import cache

from apps.core.locks import redis_lock
from apps.sprints.tests.conftest import api


def make_active_sprint(project, manager, member) -> tuple[int, int]:
    today = date.today()
    sprint = (
        api(manager)
        .post(
            f"/api/projects/{project.id}/sprints/",
            {
                "name": "S1",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=7)).isoformat(),
            },
            format="json",
        )
        .data["id"]
    )
    task = (
        api(member)
        .post(f"/api/projects/{project.id}/tasks/", {"title": "T"}, format="json")
        .data["id"]
    )
    api(manager).post(
        f"/api/sprints/{sprint}/tasks/", {"task_ids": [task]}, format="json"
    )
    return sprint, task


@pytest.mark.django_db
def test_active_sprint_endpoint_and_cache(project, manager, member):
    url = f"/api/projects/{project.id}/sprints/active/"
    assert api(member).get(url).status_code == 404
    sprint, task = make_active_sprint(project, manager, member)
    assert api(member).get(url).status_code == 404

    api(manager).post(f"/api/sprints/{sprint}/start/", {}, format="json")
    data = api(member).get(url).data
    assert data["id"] == sprint
    assert data["by_status"]["todo"] == 1
    assert cache.get(f"project:{project.id}:active-sprint")["id"] == sprint

    api(manager).patch(
        f"/api/tasks/{task}/status/", {"status": "in_progress"}, format="json"
    )
    fresh = api(member).get(url).data
    assert fresh["by_status"] == {"todo": 0, "in_progress": 1, "review": 0, "done": 0}

    api(manager).post(f"/api/sprints/{sprint}/close/", {}, format="json")
    assert api(member).get(url).status_code == 404


@pytest.mark.django_db
def test_active_sprint_hidden_from_outsiders(project, manager, member, outsider):
    make_active_sprint(project, manager, member)
    assert (
        api(outsider).get(f"/api/projects/{project.id}/sprints/active/").status_code
        == 404
    )


@pytest.mark.django_db
def test_start_returns_conflict_while_locked(project, manager, member):
    sprint, _ = make_active_sprint(project, manager, member)
    with redis_lock(f"project:{project.id}:sprints"):
        response = api(manager).post(f"/api/sprints/{sprint}/start/", {}, format="json")
    assert response.status_code == 409
    assert (
        api(manager)
        .post(f"/api/sprints/{sprint}/start/", {}, format="json")
        .status_code
        == 200
    )


@pytest.mark.django_db
def test_task_creation_returns_conflict_while_locked(project, member):
    with redis_lock(f"project:{project.id}:tasks"):
        response = api(member).post(
            f"/api/projects/{project.id}/tasks/", {"title": "Busy"}, format="json"
        )
    assert response.status_code == 409
