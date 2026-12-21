import pytest
from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.projects.models import ProjectMember
from apps.tasks.tests.conftest import api


def board_url(project) -> str:
    return f"/api/projects/{project.id}/board/"


@pytest.mark.django_db
def test_board_is_cached_and_reset_on_change(project, member, manager, task_id):
    client = api(member)
    with CaptureQueriesContext(connection) as first:
        first_response = client.get(board_url(project))
    with CaptureQueriesContext(connection) as second:
        second_response = client.get(board_url(project))
    assert first_response.data == second_response.data
    assert len(second) < len(first)
    assert cache.get(f"project:{project.id}:board") is not None

    api(manager).patch(
        f"/api/tasks/{task_id}/status/", {"status": "in_progress"}, format="json"
    )
    board = client.get(board_url(project)).data
    assert len(board["in_progress"]) == 1
    assert board["todo"] == []


@pytest.mark.django_db
def test_board_reset_on_new_task_and_label(project, member, manager, task_id):
    client = api(member)
    client.get(board_url(project))
    client.post(
        f"/api/projects/{project.id}/tasks/", {"title": "Second"}, format="json"
    )
    assert len(client.get(board_url(project)).data["todo"]) == 2

    label = (
        api(manager)
        .post(f"/api/projects/{project.id}/labels/", {"name": "Bug"}, format="json")
        .data
    )
    client.patch(f"/api/tasks/{task_id}/", {"label_ids": [label["id"]]}, format="json")
    cards = client.get(board_url(project)).data["todo"]
    assert any(card["labels"] for card in cards)


@pytest.mark.django_db
def test_board_cache_does_not_bypass_permissions(project, member, outsider, task_id):
    api(member).get(board_url(project))
    assert api(outsider).get(board_url(project)).status_code == 404


@pytest.mark.django_db
def test_role_cache_follows_role_changes(project, owner, member, other_member, task_id):
    url = f"/api/tasks/{task_id}/"
    assert (
        api(other_member).patch(url, {"title": "Nope"}, format="json").status_code
        == 403
    )
    assert cache.get(f"project:{project.id}:role:{other_member.id}") == "member"

    entry = ProjectMember.objects.get(project=project, user=other_member)
    promote = api(owner).patch(
        f"/api/projects/{project.id}/members/{entry.id}/",
        {"role": "manager"},
        format="json",
    )
    assert promote.status_code == 200
    assert (
        api(other_member).patch(url, {"title": "Now ok"}, format="json").status_code
        == 200
    )

    entry.delete()
    assert api(other_member).get(url).status_code == 404


@pytest.mark.django_db
def test_transfer_ownership_resets_roles(project, owner, manager, task_id):
    api(owner).get(f"/api/tasks/{task_id}/")
    api(manager).get(f"/api/tasks/{task_id}/")
    api(owner).post(
        f"/api/projects/{project.id}/transfer-ownership/",
        {"user_id": manager.id},
        format="json",
    )
    assert cache.get(f"project:{project.id}:role:{owner.id}") is None
    assert cache.get(f"project:{project.id}:role:{manager.id}") is None
