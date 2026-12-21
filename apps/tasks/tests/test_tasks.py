from datetime import date, timedelta

import pytest

from apps.tasks.models import Task
from apps.tasks.tests.conftest import api


def tasks_url(project) -> str:
    return f"/api/projects/{project.id}/tasks/"


@pytest.mark.django_db
def test_create_task_numbers_are_sequential(project, member):
    first = api(member).post(tasks_url(project), {"title": "A"}, format="json")
    second = api(member).post(tasks_url(project), {"title": "B"}, format="json")
    assert first.status_code == 201
    assert first.data["ref"] == "TSK-1"
    assert second.data["ref"] == "TSK-2"
    assert first.data["status"] == "todo"
    assert first.data["reporter"]["email"] == member.email


@pytest.mark.django_db
def test_outsider_cannot_see_or_create(project, outsider, task_id):
    assert api(outsider).get(tasks_url(project)).status_code == 404
    assert (
        api(outsider)
        .post(tasks_url(project), {"title": "X"}, format="json")
        .status_code
        == 404
    )
    assert api(outsider).get(f"/api/tasks/{task_id}/").status_code == 404


@pytest.mark.django_db
def test_create_validation(project, member, outsider):
    past = (date.today() - timedelta(days=1)).isoformat()
    assert (
        api(member).post(tasks_url(project), {"title": " "}, format="json").status_code
        == 400
    )
    assert (
        api(member)
        .post(tasks_url(project), {"title": "A", "due_date": past}, format="json")
        .status_code
        == 400
    )
    bad_assignee = api(member).post(
        tasks_url(project), {"title": "A", "assignee_id": outsider.id}, format="json"
    )
    assert bad_assignee.status_code == 400


@pytest.mark.django_db
def test_archived_project_blocks_new_tasks(project, member):
    project.is_archived = True
    project.save()
    assert (
        api(member).post(tasks_url(project), {"title": "A"}, format="json").status_code
        == 400
    )


@pytest.mark.django_db
def test_edit_permissions(project, member, other_member, manager, task_id):
    url = f"/api/tasks/{task_id}/"
    assert (
        api(other_member).patch(url, {"title": "Hack"}, format="json").status_code
        == 403
    )
    assert api(member).patch(url, {"title": "Mine"}, format="json").status_code == 200
    assert (
        api(manager).patch(url, {"priority": "high"}, format="json").status_code == 200
    )


@pytest.mark.django_db
def test_delete_permissions(member, other_member, manager, task_id):
    url = f"/api/tasks/{task_id}/"
    assert api(other_member).delete(url).status_code == 403
    assert api(manager).delete(url).status_code == 204
    assert not Task.objects.filter(pk=task_id).exists()


@pytest.mark.django_db
def test_status_and_assign(project, member, other_member, manager, outsider, task_id):
    status_url = f"/api/tasks/{task_id}/status/"
    assign_url = f"/api/tasks/{task_id}/assign/"
    assert (
        api(manager)
        .patch(assign_url, {"assignee_id": other_member.id}, format="json")
        .data["assignee"]["id"]
        == other_member.id
    )
    assert (
        api(other_member)
        .patch(status_url, {"status": "in_progress"}, format="json")
        .status_code
        == 200
    )
    assert (
        api(manager).patch(status_url, {"status": "nope"}, format="json").status_code
        == 400
    )
    assert (
        api(manager)
        .patch(assign_url, {"assignee_id": outsider.id}, format="json")
        .status_code
        == 400
    )
    assert (
        api(manager)
        .patch(assign_url, {"assignee_id": None}, format="json")
        .data["assignee"]
        is None
    )


@pytest.mark.django_db
def test_list_filters_and_ordering(project, member, other_member, manager):
    client = api(member)
    client.post(
        tasks_url(project),
        {"title": "Fix login bug", "priority": "high", "assignee_id": other_member.id},
        format="json",
    )
    client.post(
        tasks_url(project), {"title": "Write docs", "priority": "low"}, format="json"
    )
    done = client.post(
        tasks_url(project), {"title": "Deploy", "priority": "critical"}, format="json"
    )
    for step in ("in_progress", "done"):
        api(manager).patch(
            f"/api/tasks/{done.data['id']}/status/", {"status": step}, format="json"
        )

    def titles(query: str) -> list[str]:
        response = client.get(f"{tasks_url(project)}?{query}")
        assert response.status_code == 200
        return [item["title"] for item in response.data["results"]]

    assert titles("search=login") == ["Fix login bug"]
    assert titles("search=TSK-2") == ["Write docs"]
    assert titles("status=done") == ["Deploy"]
    assert set(titles("status=todo&status=done")) == {
        "Fix login bug",
        "Write docs",
        "Deploy",
    }
    assert titles("assignee=none").count("Fix login bug") == 0
    assert titles(f"assignee={other_member.id}") == ["Fix login bug"]
    assert titles("ordering=-priority") == ["Deploy", "Fix login bug", "Write docs"]
    assert titles("ordering=priority")[0] == "Write docs"
    assert client.get(f"{tasks_url(project)}?status=bad").status_code == 400
    assert client.get(f"{tasks_url(project)}?assignee=abc").status_code == 400


@pytest.mark.django_db
def test_overdue_filter(project, member):
    task = Task.objects.create(
        project=project,
        number=1,
        title="Old",
        due_date=date.today() - timedelta(days=2),
    )
    Task.objects.create(
        project=project,
        number=2,
        title="Later",
        due_date=date.today() + timedelta(days=2),
    )
    response = api(member).get(f"{tasks_url(project)}?overdue=true")
    assert [item["id"] for item in response.data["results"]] == [task.id]
    assert response.data["results"][0]["is_overdue"] is True


@pytest.mark.django_db
def test_my_tasks(project, member, other_member, manager):
    client = api(manager)
    mine = client.post(
        tasks_url(project), {"title": "Mine", "assignee_id": member.id}, format="json"
    )
    client.post(
        tasks_url(project),
        {"title": "Theirs", "assignee_id": other_member.id},
        format="json",
    )
    response = api(member).get("/api/tasks/my/")
    assert [item["id"] for item in response.data["results"]] == [mine.data["id"]]
    assert response.data["results"][0]["project"]["key"] == "TSK"


@pytest.mark.django_db
def test_board_groups_by_status(project, member, task_id):
    for step in ("in_progress", "review"):
        api(member).patch(
            f"/api/tasks/{task_id}/status/", {"status": step}, format="json"
        )
    board = api(member).get(f"/api/projects/{project.id}/board/").data
    assert set(board) == {"todo", "in_progress", "review", "done"}
    assert len(board["review"]) == 1
    assert board["todo"] == []


@pytest.mark.django_db
def test_list_query_count_is_constant(project, member, django_assert_max_num_queries):
    for index in range(15):
        api(member).post(
            tasks_url(project),
            {"title": f"T{index}", "assignee_id": member.id},
            format="json",
        )
    with django_assert_max_num_queries(8):
        response = api(member).get(tasks_url(project))
    assert response.data["count"] == 15


@pytest.mark.django_db
def test_invalid_status_transition(manager, task_id):
    url = f"/api/tasks/{task_id}/status/"
    assert api(manager).patch(url, {"status": "done"}, format="json").status_code == 400
    assert api(manager).patch(url, {"status": "todo"}, format="json").status_code == 400
    assert (
        api(manager).patch(url, {"status": "in_progress"}, format="json").status_code
        == 200
    )
    assert api(manager).patch(url, {"status": "done"}, format="json").status_code == 200
    assert api(manager).patch(url, {"status": "todo"}, format="json").status_code == 400
    assert (
        api(manager).patch(url, {"status": "in_progress"}, format="json").status_code
        == 200
    )
