import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.projects.models import ProjectMember
from apps.users.models import Profile, User


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def make_user(email: str, verified: bool = True) -> User:
    user = User.objects.create_user(
        email=email, password="Str0ng-pass-123", is_email_verified=verified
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
def outsider() -> User:
    return make_user("outsider@example.com")


@pytest.fixture
def project(owner, manager, member) -> int:
    response = api(owner).post(
        "/api/projects/",
        {"name": "Taskora", "key": "tsk", "description": "Demo"},
        format="json",
    )
    assert response.status_code == 201
    project_id = response.data["id"]
    ProjectMember.objects.create(project_id=project_id, user=manager, role="manager")
    ProjectMember.objects.create(project_id=project_id, user=member, role="member")
    return project_id


@pytest.mark.django_db
def test_create_project_makes_owner_member(owner):
    response = api(owner).post(
        "/api/projects/", {"name": "Alpha", "key": "alp"}, format="json"
    )
    assert response.status_code == 201
    assert response.data["key"] == "ALP"
    assert response.data["my_role"] == "owner"
    assert response.data["members_count"] == 1


@pytest.mark.django_db
def test_create_requires_auth_and_verified_email():
    assert api().post("/api/projects/", {}, format="json").status_code == 401
    unverified = make_user("new@example.com", verified=False)
    response = api(unverified).post(
        "/api/projects/", {"name": "A", "key": "AB"}, format="json"
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_duplicate_key_and_bad_key_rejected(owner, project):
    duplicate = api(owner).post(
        "/api/projects/", {"name": "Other", "key": "TSK"}, format="json"
    )
    bad = api(owner).post(
        "/api/projects/", {"name": "Other", "key": "a-b"}, format="json"
    )
    assert duplicate.status_code == 400
    assert bad.status_code == 400


@pytest.mark.django_db
def test_list_shows_only_own_projects(owner, outsider, project):
    assert api(owner).get("/api/projects/").data["count"] == 1
    assert api(outsider).get("/api/projects/").data["count"] == 0


@pytest.mark.django_db
def test_list_filters(owner, member, project):
    by_role = api(member).get("/api/projects/?role=member")
    wrong_role = api(member).get("/api/projects/?role=owner")
    invalid = api(member).get("/api/projects/?role=boss")
    assert by_role.data["count"] == 1
    assert wrong_role.data["count"] == 0
    assert invalid.status_code == 400


@pytest.mark.django_db
def test_outsider_gets_404(outsider, project):
    assert api(outsider).get(f"/api/projects/{project}/").status_code == 404


@pytest.mark.django_db
def test_update_needs_manager(manager, member, project):
    url = f"/api/projects/{project}/"
    assert api(member).patch(url, {"name": "X"}, format="json").status_code == 403
    assert api(manager).patch(url, {"name": "X"}, format="json").status_code == 200


@pytest.mark.django_db
def test_delete_only_owner(owner, manager, project):
    url = f"/api/projects/{project}/"
    assert api(manager).delete(url).status_code == 403
    assert api(owner).delete(url).status_code == 204


@pytest.mark.django_db
def test_add_member_rules(owner, manager, outsider, project):
    url = f"/api/projects/{project}/members/"
    manager_adds_manager = api(manager).post(
        url, {"email": outsider.email, "role": "manager"}, format="json"
    )
    manager_adds_member = api(manager).post(
        url, {"email": outsider.email, "role": "member"}, format="json"
    )
    again = api(owner).post(url, {"email": outsider.email}, format="json")
    assert manager_adds_manager.status_code == 400
    assert manager_adds_member.status_code == 201
    assert again.status_code == 400


@pytest.mark.django_db
def test_member_cannot_add_members(member, outsider, project):
    response = api(member).post(
        f"/api/projects/{project}/members/", {"email": outsider.email}, format="json"
    )
    assert response.status_code == 403


@pytest.mark.django_db
def test_change_role_only_owner(owner, manager, member, project):
    target = ProjectMember.objects.get(project_id=project, user=member)
    url = f"/api/projects/{project}/members/{target.id}/"
    assert (
        api(manager).patch(url, {"role": "manager"}, format="json").status_code == 403
    )
    assert api(owner).patch(url, {"role": "manager"}, format="json").status_code == 200
    owner_member = ProjectMember.objects.get(project_id=project, user=owner)
    owner_url = f"/api/projects/{project}/members/{owner_member.id}/"
    assert (
        api(owner).patch(owner_url, {"role": "member"}, format="json").status_code
        == 400
    )


@pytest.mark.django_db
def test_remove_member_rules(owner, manager, member, project):
    manager_member = ProjectMember.objects.get(project_id=project, user=manager)
    member_member = ProjectMember.objects.get(project_id=project, user=member)
    owner_member = ProjectMember.objects.get(project_id=project, user=owner)
    base = f"/api/projects/{project}/members"
    assert api(member).delete(f"{base}/{manager_member.id}/").status_code == 403
    assert api(manager).delete(f"{base}/{owner_member.id}/").status_code == 403
    assert api(manager).delete(f"{base}/{member_member.id}/").status_code == 204
    assert api(manager).delete(f"{base}/{manager_member.id}/").status_code == 204


@pytest.mark.django_db
def test_transfer_ownership(owner, manager, project):
    response = api(owner).post(
        f"/api/projects/{project}/transfer-ownership/",
        {"user_id": manager.id},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["my_role"] == "manager"
    assert response.data["owner"]["id"] == manager.id
    roles = dict(
        ProjectMember.objects.filter(project_id=project).values_list("user_id", "role")
    )
    assert roles[manager.id] == "owner"
    assert roles[owner.id] == "manager"


@pytest.mark.django_db
def test_members_list_filter(member, project):
    response = api(member).get(f"/api/projects/{project}/members/?role=manager")
    assert response.status_code == 200
    assert len(response.data) == 1


@pytest.mark.django_db
def test_archived_projects_listed_without_filter(owner, project):
    api(owner).patch(f"/api/projects/{project}/", {"is_archived": True}, format="json")
    assert api(owner).get("/api/projects/").data["count"] == 1
    assert api(owner).get("/api/projects/?is_archived=false").data["count"] == 0
    assert api(owner).get("/api/projects/?is_archived=true").data["count"] == 1
