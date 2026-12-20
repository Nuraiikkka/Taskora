from typing import Any

from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.users.cache import forget_user_language
from apps.users.models import User


@receiver(post_save, sender=User)
def reset_language_cache(sender: Any, instance: User, **kwargs: Any) -> None:
    forget_user_language(instance.pk)
