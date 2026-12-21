from io import StringIO

import pytest
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.activity.models import Notification
from apps.core.management.commands.seed_demo import DEMO_PASSWORD
from apps.projects.models import Project
from apps.sprints.models import Sprint, SprintStatus
from apps.tasks.models import Task
from apps.users.models import User


@pytest.fixture
def seeded(db):
    call_command("seed_demo", stdout=StringIO())


def test_seed_creates_demo_data(seeded):
    assert User.objects.filter(email__endswith="@demo.local").count() == 4
    project = Project.objects.get(key="DEMO")
    assert project.members.count() == 4
    assert Task.objects.filter(project=project).count() == 8
    statuses = set(Sprint.objects.values_list("status", flat=True))
    assert statuses == {SprintStatus.CLOSED, SprintStatus.ACTIVE, SprintStatus.PLANNED}
    assert Notification.objects.exists()


def test_seed_is_idempotent_and_reset_rebuilds(seeded):
    call_command("seed_demo", stdout=StringIO())
    assert Project.objects.filter(key="DEMO").count() == 1
    call_command("seed_demo", "--reset", stdout=StringIO())
    assert Project.objects.filter(key="DEMO").count() == 1
    assert Task.objects.count() == 8


def test_demo_user_can_log_in_and_see_the_board(seeded):
    client = APIClient()
    tokens = client.post(
        "/api/users/login/",
        {"email": "manager@demo.local", "password": DEMO_PASSWORD},
        format="json",
    ).data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    project = Project.objects.get(key="DEMO")
    board = client.get(f"/api/projects/{project.id}/board/")
    assert board.status_code == 200
    assert client.get("/api/users/me/")["Content-Language"] == "ru"
