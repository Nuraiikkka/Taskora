from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.projects.cache import forget_role
from apps.projects.models import ProjectMember


@receiver([post_save, post_delete], sender=ProjectMember)
def reset_role_cache(sender: Any, instance: ProjectMember, **kwargs: Any) -> None:
    forget_role(instance.project_id, instance.user_id)
