import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.users.models import User


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def login(client: APIClient, email: str, password: str = "wrong-password"):
    return client.post(
        "/api/users/login/", {"email": email, "password": password}, format="json"
    )


@pytest.mark.django_db
def test_login_is_limited_per_ip_and_email(settings):
    settings.RATE_LIMITS = {**settings.RATE_LIMITS, "login": (3, 60)}
    client = APIClient()
    for _ in range(3):
        assert login(client, "a@example.com").status_code == 401
    blocked = login(client, "a@example.com")
    assert blocked.status_code == 429
    assert int(blocked["Retry-After"]) > 0
    assert login(client, "other@example.com").status_code == 401


@pytest.mark.django_db
def test_register_is_limited(settings):
    settings.RATE_LIMITS = {**settings.RATE_LIMITS, "register": (2, 60)}
    client = APIClient()
    codes = [
        client.post(
            "/api/users/register/", {"email": f"u{i}@example.com"}, format="json"
        ).status_code
        for i in range(3)
    ]
    assert codes == [400, 400, 429]


@pytest.mark.django_db
def test_user_limit_does_not_affect_other_users(settings):
    settings.RATE_LIMITS = {**settings.RATE_LIMITS, "project_create": (2, 60)}
    first = User.objects.create_user(
        "one@example.com", "Str0ng-pass-123", is_email_verified=True
    )
    second = User.objects.create_user(
        "two@example.com", "Str0ng-pass-123", is_email_verified=True
    )

    def create(user: User, key: str) -> int:
        client = APIClient()
        client.force_authenticate(user)
        return client.post(
            "/api/projects/", {"name": f"P {key}", "key": key}, format="json"
        ).status_code

    assert [create(first, "AA"), create(first, "AB"), create(first, "AC")] == [
        201,
        201,
        429,
    ]
    assert create(second, "BA") == 201
