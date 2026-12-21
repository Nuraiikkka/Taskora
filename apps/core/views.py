from datetime import datetime

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.serializers import HealthSerializer
from apps.core.tasks import HEARTBEAT_KEY


def database_is_up() -> bool:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except Exception:
        return False
    return True


def redis_is_up() -> bool:
    try:
        cache.set("core:ping", "pong", 10)
        return cache.get("core:ping") == "pong"
    except Exception:
        return False


def beat_status() -> dict:
    raw = cache.get(HEARTBEAT_KEY) if redis_is_up() else None
    if raw is None:
        return {"alive": False, "age_seconds": None}
    age = int((timezone.now() - datetime.fromisoformat(raw)).total_seconds())
    return {"alive": age <= settings.HEARTBEAT_MAX_AGE_SECONDS, "age_seconds": age}


class HealthView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    def get(self, request: Request) -> Response:
        database, redis = database_is_up(), redis_is_up()
        beat = beat_status()
        healthy = database and redis and beat["alive"]
        serializer = HealthSerializer(
            {
                "status": "ok" if healthy else "degraded",
                "database": database,
                "redis": redis,
                "celery_beat": beat,
            }
        )
        code = (
            status.HTTP_200_OK
            if database and redis
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(serializer.data, status=code)
