from typing import Any

from django.db.models.signals import m2m_changed, post_delete, post_save
from django.dispatch import receiver

from apps.tasks.cache import forget_board
from apps.tasks.models import Label, Task


@receiver([post_save, post_delete], sender=Task)
@receiver([post_save, post_delete], sender=Label)
def reset_board_cache(sender: Any, instance: Task | Label, **kwargs: Any) -> None:
    forget_board(instance.project_id)


@receiver(m2m_changed, sender=Task.labels.through)
def reset_board_on_labels(
    sender: Any, instance: Task | Label, action: str, **kwargs: Any
) -> None:
    if action in ("post_add", "post_remove", "post_clear"):
        forget_board(instance.project_id)
