from datetime import date, timedelta

import pytest
from django.core import mail
from django.core.cache import cache

from apps.activity.models import Notification
from apps.sprints.models import Sprint
from apps.sprints.tasks import notify_ending_sprints, send_sprint_report
from apps.sprints.tests.conftest import api


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def active_sprint(project, manager, member, assignee=None) -> int:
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
    payload = {"title": "T"}
    if assignee:
        payload["assignee_id"] = assignee.id
    task = (
        api(member)
        .post(f"/api/projects/{project.id}/tasks/", payload, format="json")
        .data["id"]
    )
    api(manager).post(
        f"/api/sprints/{sprint}/tasks/", {"task_ids": [task]}, format="json"
    )
    api(manager).post(f"/api/sprints/{sprint}/start/", {}, format="json")
    return sprint


@pytest.mark.django_db
def test_closing_sprint_mails_report_to_managers(project, owner, manager, member):
    sprint = active_sprint(project, manager, member)
    mail.outbox.clear()
    api(manager).post(f"/api/sprints/{sprint}/close/", {}, format="json")
    reports = [m for m in mail.outbox if m.subject.startswith("Sprint report")]
    assert {tuple(m.to) for m in reports} == {(owner.email,), (manager.email,)}
    assert "Completed 0 of 1 tasks." in reports[0].body


@pytest.mark.django_db
def test_report_is_not_sent_for_open_sprint(project, manager, member):
    sprint = active_sprint(project, manager, member)
    mail.outbox.clear()
    assert send_sprint_report.delay(sprint).get() == 0
    assert mail.outbox == []


@pytest.mark.django_db
def test_ending_sprint_notifies_managers_and_assignees(
    project, owner, manager, member, other_member
):
    sprint = active_sprint(project, manager, member, assignee=other_member)
    Sprint.objects.filter(pk=sprint).update(end_date=date.today() + timedelta(days=1))
    assert notify_ending_sprints.delay().get() == 1
    notified = set(
        Notification.objects.filter(activity__verb="sprint.ending").values_list(
            "recipient_id", flat=True
        )
    )
    assert notified == {owner.id, manager.id, other_member.id}
    assert notify_ending_sprints.delay().get() == 0


@pytest.mark.django_db
def test_sprint_not_ending_tomorrow_is_ignored(project, manager, member):
    active_sprint(project, manager, member)
    assert notify_ending_sprints.delay().get() == 0
