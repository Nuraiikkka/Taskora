from django.utils import translation
from rest_framework.request import Request
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken
from rest_framework_simplejwt.tokens import Token

from apps.users.cache import get_user_language, is_token_blacklisted


class RedisJWTAuthentication(JWTAuthentication):
    """JWT auth that rejects tokens added to the Redis blacklist on logout."""

    def get_validated_token(self, raw_token: bytes) -> Token:
        token = super().get_validated_token(raw_token)
        if is_token_blacklisted(token["jti"]):
            raise InvalidToken("Token is blacklisted")
        return token

    def authenticate(self, request: Request):
        result = super().authenticate(request)
        if result is not None:
            translation.activate(get_user_language(result[0]))
        return result
