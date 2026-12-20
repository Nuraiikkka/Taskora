import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.projects.models import Project, ProjectMember
from apps.users.models import Profile, User


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def make_user(email: str) -> User:
    user = User.objects.create_user(
        email=email, password="Str0ng-pass-123", is_email_verified=True
    )
    Profile.objects.create(user=user, first_name=email.split("@")[0])
    return user


def api(user: User | None = None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


@pytest.fixture
def owner() -> User:
    return make_user("owner@example.com")


@pytest.fixture
def manager() -> User:
    return make_user("manager@example.com")


@pytest.fixture
def member() -> User:
    return make_user("member@example.com")


@pytest.fixture
def other_member() -> User:
    return make_user("other@example.com")


@pytest.fixture
def outsider() -> User:
    return make_user("outsider@example.com")


@pytest.fixture
def project(owner, manager, member, other_member) -> Project:
    project = Project.objects.create(name="Taskora", key="TSK", owner=owner)
    for user, role in [
        (owner, "owner"),
        (manager, "manager"),
        (member, "member"),
        (other_member, "member"),
    ]:
        ProjectMember.objects.create(project=project, user=user, role=role)
    return project


@pytest.fixture
def task_id(project, member) -> int:
    response = api(member).post(
        f"/api/projects/{project.id}/tasks/", {"title": "First task"}, format="json"
    )
    assert response.status_code == 201
    return response.data["id"]
