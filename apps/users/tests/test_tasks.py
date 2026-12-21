from datetime import timedelta

import pytest
from django.core import mail
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.users.cache import delete_otp
from apps.users.models import User
from apps.users.tasks import delete_unverified_users, send_otp_email_task
from apps.users.tests.test_auth import PASSWORD, last_code, register


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


def make_user(email: str, days_old: int, verified: bool = False, staff: bool = False):
    user = User.objects.create_user(
        email=email, password=PASSWORD, is_email_verified=verified, is_staff=staff
    )
    User.objects.filter(pk=user.pk).update(
        created_at=timezone.now() - timedelta(days=days_old)
    )
    return user


@pytest.mark.django_db
def test_delete_unverified_removes_only_stale_accounts():
    make_user("stale@example.com", 10)
    make_user("fresh@example.com", 1)
    make_user("verified@example.com", 10, verified=True)
    make_user("staff@example.com", 10, staff=True)
    assert delete_unverified_users.delay().get() == 1
    left = set(User.objects.values_list("email", flat=True))
    assert left == {"fresh@example.com", "verified@example.com", "staff@example.com"}


@pytest.mark.django_db
def test_otp_email_is_sent_by_task_and_code_stays_out_of_arguments():
    client = APIClient()
    register(client)
    user = User.objects.get(email="a@example.com")
    assert len(mail.outbox) == 1
    assert last_code() in mail.outbox[0].body
    assert send_otp_email_task.delay(user.id).get() is True
    delete_otp(user.id)
    assert send_otp_email_task.delay(user.id).get() is False
    assert len(mail.outbox) == 2


@pytest.mark.django_db
def test_welcome_email_after_verification():
    client = APIClient()
    register(client)
    client.post(
        "/api/users/verify-email/",
        {"email": "a@example.com", "code": last_code()},
        format="json",
    )
    assert [m.subject for m in mail.outbox][-1] == "Welcome to Taskora"


@pytest.mark.django_db
def test_email_notifications_can_be_switched_off():
    user = make_user("me@example.com", 0, verified=True)
    client = APIClient()
    client.force_authenticate(user)
    assert client.get("/api/users/me/").data["email_notifications"] is True
    response = client.patch(
        "/api/users/me/update/", {"email_notifications": False}, format="json"
    )
    assert response.data["email_notifications"] is False
    user.refresh_from_db()
    assert user.email_notifications is False
