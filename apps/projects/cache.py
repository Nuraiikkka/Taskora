from django.conf import settings
from django.core.cache import cache

from apps.core.cache import invalidate
from apps.projects.models import ProjectMember

NOT_A_MEMBER = "-"


def _role_key(project_id: int, user_id: int) -> str:
    return f"project:{project_id}:role:{user_id}"


def get_cached_role(project_id: int, user_id: int) -> str | None:
    key = _role_key(project_id, user_id)
    role = cache.get(key)
    if role is None:
        role = (
            ProjectMember.objects.filter(project_id=project_id, user_id=user_id)
            .values_list("role", flat=True)
            .first()
        ) or NOT_A_MEMBER
        cache.set(key, role, settings.ROLE_CACHE_SECONDS)
    return None if role == NOT_A_MEMBER else role


def forget_role(project_id: int, user_id: int) -> None:
    invalidate([_role_key(project_id, user_id)])


def forget_project_roles(project_id: int) -> None:
    user_ids = ProjectMember.objects.filter(project_id=project_id).values_list(
        "user_id", flat=True
    )
    invalidate(_role_key(project_id, user_id) for user_id in user_ids)
