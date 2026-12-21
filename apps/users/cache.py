import secrets
from hmac import compare_digest
from typing import Any

from django.conf import settings
from django.core.cache import cache


def _otp_key(user_id: int) -> str:
    return f"otp:code:{user_id}"


def _attempts_key(user_id: int) -> str:
    return f"otp:attempts:{user_id}"


def _cooldown_key(user_id: int) -> str:
    return f"otp:cooldown:{user_id}"


def _blacklist_key(jti: str) -> str:
    return f"jwt:blacklist:{jti}"


def create_otp(user_id: int) -> str:
    code = f"{secrets.randbelow(10**6):06d}"
    cache.set(_otp_key(user_id), code, settings.OTP_TTL_SECONDS)
    cache.set(_attempts_key(user_id), 0, settings.OTP_TTL_SECONDS)
    cache.set(_cooldown_key(user_id), 1, settings.OTP_RESEND_SECONDS)
    return code


def peek_otp(user_id: int) -> str | None:
    return cache.get(_otp_key(user_id))


def can_resend_otp(user_id: int) -> bool:
    return cache.get(_cooldown_key(user_id)) is None


def check_otp(user_id: int, code: str) -> bool:
    saved = cache.get(_otp_key(user_id))
    if saved is None:
        return False
    attempts = cache.get(_attempts_key(user_id), 0) + 1
    if attempts > settings.OTP_MAX_ATTEMPTS:
        delete_otp(user_id)
        return False
    cache.set(_attempts_key(user_id), attempts, settings.OTP_TTL_SECONDS)
    if compare_digest(saved, code):
        delete_otp(user_id)
        return True
    return False


def delete_otp(user_id: int) -> None:
    cache.delete_many([_otp_key(user_id), _attempts_key(user_id)])


def blacklist_token(jti: str, ttl_seconds: int) -> None:
    if ttl_seconds > 0:
        cache.set(_blacklist_key(jti), 1, ttl_seconds)


def is_token_blacklisted(jti: str) -> bool:
    return cache.get(_blacklist_key(jti)) is not None


def _language_key(user_id: int) -> str:
    return f"user:language:{user_id}"


def get_user_language(user: Any) -> str:
    key = _language_key(user.pk)
    language = cache.get(key)
    if language is None:
        language = user.language
        cache.set(key, language, settings.LANGUAGE_CACHE_SECONDS)
    return language


def forget_user_language(user_id: int) -> None:
    cache.delete(_language_key(user_id))
