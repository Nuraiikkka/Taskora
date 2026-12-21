import pytest
from django.core import mail
from django.core.cache import cache

from apps.projects.tasks import send_weekly_digest
from apps.projects.tests.conftest import api


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def create_task(client, project, title: str) -> int:
    return client.post(
        f"/api/projects/{project.id}/tasks/", {"title": title}, format="json"
    ).data["id"]


@pytest.mark.django_db
def test_export_is_queued_and_mailed_as_csv(project, manager, member, outsider):
    task_id = create_task(api(member), project, "Write docs")
    mail.outbox.clear()
    url = f"/api/projects/{project.id}/export/"
    assert api(member).post(url, {}, format="json").status_code == 403
    assert api(outsider).post(url, {}, format="json").status_code == 404

    response = api(manager).post(url, {}, format="json")
    assert response.status_code == 202
    assert response.data["email"] == manager.email
    message = mail.outbox[-1]
    assert message.to == [manager.email]
    name, content, mimetype = message.attachments[0]
    assert name == "TSK-tasks.csv"
    assert mimetype == "text/csv"
    assert "TSK-1,Write docs,todo,medium" in content
    assert task_id


@pytest.mark.django_db
def test_export_is_rate_limited(project, manager, settings):
    settings.RATE_LIMITS = {**settings.RATE_LIMITS, "project_export": (1, 60)}
    url = f"/api/projects/{project.id}/export/"
    assert api(manager).post(url, {}, format="json").status_code == 202
    assert api(manager).post(url, {}, format="json").status_code == 429


@pytest.mark.django_db
def test_weekly_digest_goes_to_owner_and_managers(project, owner, manager, member):
    client = api(manager)
    first = create_task(client, project, "One")
    create_task(client, project, "Two")
    for step in ("in_progress", "done"):
        client.patch(f"/api/tasks/{first}/status/", {"status": step}, format="json")
    mail.outbox.clear()

    assert send_weekly_digest.delay().get() == 2
    recipients = {tuple(m.to) for m in mail.outbox}
    assert recipients == {(owner.email,), (manager.email,)}
    assert "Taskora: 2 new, 1 done, 1 open, 0 overdue" in mail.outbox[0].body


@pytest.mark.django_db
def test_digest_skips_archived_projects_and_opted_out_users(
    project, owner, manager, member
):
    create_task(api(member), project, "One")
    manager.email_notifications = False
    manager.save()
    project.is_archived = True
    project.save()
    mail.outbox.clear()
    assert send_weekly_digest.delay().get() == 0
    project.is_archived = False
    project.save()
    assert send_weekly_digest.delay().get() == 1
    assert mail.outbox[0].to == [owner.email]
