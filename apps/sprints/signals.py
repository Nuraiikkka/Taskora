from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.sprints.cache import forget_active_sprint
from apps.sprints.models import Sprint, SprintTask
from apps.tasks.models import Task


@receiver([post_save, post_delete], sender=Sprint)
@receiver([post_save, post_delete], sender=Task)
def reset_on_project_change(sender: Any, instance: Any, **kwargs: Any) -> None:
    forget_active_sprint(instance.project_id)


@receiver([post_save, post_delete], sender=SprintTask)
def reset_on_sprint_task_change(
    sender: Any, instance: SprintTask, **kwargs: Any
) -> None:
    project_id = (
        Sprint.objects.filter(pk=instance.sprint_id)
        .values_list("project_id", flat=True)
        .first()
    )
    if project_id is not None:
        forget_active_sprint(project_id)
