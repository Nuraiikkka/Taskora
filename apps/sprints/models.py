from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.core.models import AbstractBaseModel


class SprintStatus(models.TextChoices):
    PLANNED = "planned", _("Planned")
    ACTIVE = "active", _("Active")
    CLOSED = "closed", _("Closed")


OPEN_STATUSES = [SprintStatus.PLANNED, SprintStatus.ACTIVE]


class Sprint(AbstractBaseModel):
    project = models.ForeignKey(
        "projects.Project", on_delete=models.CASCADE, related_name="sprints"
    )
    name = models.CharField(_("name"), max_length=100)
    goal = models.TextField(_("goal"), blank=True)
    start_date = models.DateField(_("start date"))
    end_date = models.DateField(_("end date"))
    status = models.CharField(
        max_length=10, choices=SprintStatus.choices, default=SprintStatus.PLANNED
    )
    started_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = _("sprint")
        verbose_name_plural = _("sprints")
        ordering = ["-start_date", "-id"]
        constraints = [
            models.UniqueConstraint(
                "project", Lower("name"), name="sprints_sprint_project_name_unique"
            ),
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(status="active"),
                name="sprints_sprint_single_active",
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")),
                name="sprints_sprint_dates_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["planned", "active", "closed"]),
                name="sprints_sprint_status_valid",
            ),
            models.CheckConstraint(
                condition=~models.Q(status="closed")
                | models.Q(closed_at__isnull=False),
                name="sprints_sprint_closed_has_date",
            ),
        ]
        indexes = [models.Index(fields=["project", "status"])]

    def __str__(self) -> str:
        return f"{self.name} ({self.status})"


class SprintTask(AbstractBaseModel):
    sprint = models.ForeignKey(
        Sprint, on_delete=models.CASCADE, related_name="sprint_tasks"
    )
    task = models.ForeignKey(
        "tasks.Task", on_delete=models.CASCADE, related_name="sprint_entries"
    )
    added_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
    )
    was_completed = models.BooleanField(default=False)

    class Meta:
        verbose_name = _("sprint task")
        verbose_name_plural = _("sprint tasks")
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["sprint", "task"], name="sprints_sprinttask_unique"
            ),
        ]
        indexes = [models.Index(fields=["task"])]

    def __str__(self) -> str:
        return f"{self.task_id} in {self.sprint_id}"
