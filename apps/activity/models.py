from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.models import AbstractBaseModel


class Verb(models.TextChoices):
    TASK_CREATED = "task.created", _("Task created")
    TASK_UPDATED = "task.updated", _("Task updated")
    TASK_STATUS_CHANGED = "task.status_changed", _("Task status changed")
    TASK_ASSIGNED = "task.assigned", _("Task assigned")
    TASK_DELETED = "task.deleted", _("Task deleted")
    COMMENT_ADDED = "comment.added", _("Comment added")
    SPRINT_STARTED = "sprint.started", _("Sprint started")
    SPRINT_CLOSED = "sprint.closed", _("Sprint closed")
    SPRINT_TASK_ADDED = "sprint.task_added", _("Task added to sprint")
    SPRINT_TASK_REMOVED = "sprint.task_removed", _("Task removed from sprint")
    MEMBER_ADDED = "member.added", _("Member added")
    TASK_DUE_SOON = "task.due_soon", _("Task due soon")
    TASK_OVERDUE = "task.overdue", _("Task overdue")
    SPRINT_ENDING = "sprint.ending", _("Sprint ending")


class ActivityLog(AbstractBaseModel):
    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="activity"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="activity",
    )
    verb = models.CharField(max_length=30, choices=Verb.choices)
    task = models.ForeignKey(
        "tasks.Task", on_delete=models.SET_NULL, null=True, related_name="activity"
    )
    sprint = models.ForeignKey(
        "sprints.Sprint", on_delete=models.SET_NULL, null=True, related_name="activity"
    )
    payload = models.JSONField(default=dict, blank=True)

    class Meta:
        verbose_name = _("activity log")
        verbose_name_plural = _("activity logs")
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(verb__in=[value for value, _label in Verb.choices]),
                name="activity_log_verb_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["project", "-created_at"]),
            models.Index(fields=["task", "-created_at"]),
            models.Index(fields=["verb"]),
        ]

    def __str__(self) -> str:
        return f"{self.verb} in {self.project_id}"


class Notification(AbstractBaseModel):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    activity = models.ForeignKey(
        ActivityLog, on_delete=models.CASCADE, related_name="notifications"
    )
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("notification")
        verbose_name_plural = _("notifications")
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["recipient", "activity"],
                name="activity_notification_unique",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(is_read=False, read_at__isnull=True)
                    | models.Q(is_read=True, read_at__isnull=False)
                ),
                name="activity_notification_read_consistent",
            ),
        ]
        indexes = [models.Index(fields=["recipient", "is_read", "-created_at"])]

    def __str__(self) -> str:
        return f"Notification {self.pk} for {self.recipient_id}"
