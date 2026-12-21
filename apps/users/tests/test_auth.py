import re

import pytest
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.users.models import User

PASSWORD = "Str0ng-pass-123"


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.fixture
def client() -> APIClient:
    return APIClient()


def register(client: APIClient, email: str = "a@example.com"):
    return client.post(
        "/api/users/register/",
        {"email": email, "password": PASSWORD, "password_confirm": PASSWORD},
        format="json",
    )


def last_code() -> str:
    return re.search(r"\b(\d{6})\b", mail.outbox[-1].body).group(1)


def verified_login(client: APIClient) -> dict:
    register(client)
    client.post(
        "/api/users/verify-email/",
        {"email": "a@example.com", "code": last_code()},
        format="json",
    )
    response = client.post(
        "/api/users/login/",
        {"email": "a@example.com", "password": PASSWORD},
        format="json",
    )
    return response.data


@pytest.mark.django_db
def test_register_creates_user_profile_and_sends_code(client):
    response = register(client)
    assert response.status_code == 201
    user = User.objects.get(email="a@example.com")
    assert user.profile is not None
    assert not user.is_email_verified
    assert len(mail.outbox) == 1


@pytest.mark.django_db
def test_register_duplicate_email_ignores_case(client):
    register(client)
    assert register(client, "A@Example.com").status_code == 400


@pytest.mark.django_db
def test_login_requires_verified_email(client):
    register(client)
    response = client.post(
        "/api/users/login/",
        {"email": "a@example.com", "password": PASSWORD},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_verify_email_wrong_then_right_code(client):
    register(client)
    wrong = client.post(
        "/api/users/verify-email/",
        {"email": "a@example.com", "code": "000000"},
        format="json",
    )
    assert wrong.status_code == 400
    right = client.post(
        "/api/users/verify-email/",
        {"email": "a@example.com", "code": last_code()},
        format="json",
    )
    assert right.status_code == 200
    assert User.objects.get(email="a@example.com").is_email_verified


@pytest.mark.django_db
def test_otp_blocked_after_too_many_attempts(client, settings):
    register(client)
    code = last_code()
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(settings.OTP_MAX_ATTEMPTS):
        client.post(
            "/api/users/verify-email/",
            {"email": "a@example.com", "code": wrong},
            format="json",
        )
    response = client.post(
        "/api/users/verify-email/",
        {"email": "a@example.com", "code": code},
        format="json",
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_resend_otp_has_cooldown(client):
    register(client)
    response = client.post(
        "/api/users/resend-otp/", {"email": "a@example.com"}, format="json"
    )
    assert response.status_code == 400


@pytest.mark.django_db
def test_me_requires_token(client):
    assert client.get("/api/users/me/").status_code == 401


@pytest.mark.django_db
def test_me_returns_profile(client):
    tokens = verified_login(client)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    response = client.get("/api/users/me/")
    assert response.status_code == 200
    assert response.data["email"] == "a@example.com"


@pytest.mark.django_db
def test_logout_blacklists_both_tokens(client):
    tokens = verified_login(client)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    response = client.post(
        "/api/users/logout/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert response.status_code == 204
    assert client.get("/api/users/me/").status_code == 401
    client.credentials()
    refresh = client.post(
        "/api/users/token/refresh/", {"refresh": tokens["refresh"]}, format="json"
    )
    assert refresh.status_code == 400


@pytest.mark.django_db
def test_change_password(client):
    tokens = verified_login(client)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    new_password = "An0ther-pass-456"
    response = client.post(
        "/api/users/change-password/",
        {"old_password": PASSWORD, "new_password": new_password},
        format="json",
    )
    assert response.status_code == 204
    assert User.objects.get(email="a@example.com").check_password(new_password)


def login_with_language(client: APIClient, language: str) -> User:
    user = User.objects.create_user(
        email="lang@example.com",
        password=PASSWORD,
        is_email_verified=True,
        language=language,
    )
    tokens = client.post(
        "/api/users/login/",
        {"email": "lang@example.com", "password": PASSWORD},
        format="json",
    ).data
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    return user


@pytest.mark.django_db
def test_user_language_is_cached_and_applied(client):
    user = login_with_language(client, "ru")
    response = client.get("/api/users/me/")
    assert response["Content-Language"] == "ru"
    assert cache.get(f"user:language:{user.id}") == "ru"


@pytest.mark.django_db
def test_language_change_resets_cache(client):
    user = login_with_language(client, "ru")
    client.get("/api/users/me/")
    client.patch("/api/users/me/update/", {"language": "kk"}, format="json")
    assert cache.get(f"user:language:{user.id}") is None
    assert client.get("/api/users/me/")["Content-Language"] == "kk"
    assert cache.get(f"user:language:{user.id}") == "kk"
