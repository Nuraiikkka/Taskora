import gettext
from pathlib import Path

import pytest
from django.conf import settings
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.users.tests.test_auth import PASSWORD, login_with_language

APPS = ["core", "users", "projects", "tasks", "sprints", "activity"]
APPS_DIR = Path(settings.BASE_DIR) / "apps"


def load_catalog(app: str, language: str) -> dict:
    path = APPS_DIR / app / "locale" / language / "LC_MESSAGES" / "django.mo"
    with path.open("rb") as handle:
        return gettext.GNUTranslations(handle)._catalog


@pytest.fixture(autouse=True)
def clear_cache():
    cache.clear()


@pytest.mark.parametrize("app", APPS)
@pytest.mark.parametrize("language", ["ru", "kk"])
def test_every_message_is_translated(app, language):
    source = {key for key in load_catalog(app, "en") if key}
    translated = load_catalog(app, language)
    missing = [key for key in source if not translated.get(key)]
    assert missing == []


@pytest.mark.parametrize("app", APPS)
def test_translations_keep_their_placeholders(app):
    import re

    pattern = re.compile(r"%\([a-z_]+\)[sd]")
    english = load_catalog(app, "en")
    for language in ("ru", "kk"):
        for key, text in load_catalog(app, language).items():
            if key:
                assert sorted(pattern.findall(key)) == sorted(pattern.findall(text))
                assert key in english


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("en", "Old password is incorrect."),
        ("ru", "Старый пароль неверный."),
        ("kk", "Ескі құпиясөз қате."),
    ],
)
def test_api_errors_follow_user_language(language, expected):
    client = APIClient()
    login_with_language(client, language)
    response = client.post(
        "/api/users/change-password/",
        {"old_password": "wrong-password-1", "new_password": PASSWORD + "x"},
        format="json",
    )
    assert response.status_code == 400
    assert expected in str(response.data)
    assert response["Content-Language"] == language
