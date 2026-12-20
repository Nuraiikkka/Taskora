from django.conf import settings
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _

from apps.core.models import AbstractBaseModel


class Role(models.TextChoices):
    OWNER = "owner", _("Owner")
    MANAGER = "manager", _("Manager")
    MEMBER = "member", _("Member")


ROLE_LEVEL = {Role.MEMBER: 1, Role.MANAGER: 2, Role.OWNER: 3}


class Project(AbstractBaseModel):
    name = models.CharField(_("name"), max_length=150)
    key = models.CharField(_("key"), max_length=10, unique=True)
    description = models.TextField(_("description"), blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="owned_projects",
    )
    is_archived = models.BooleanField(default=False)

    class Meta:
        verbose_name = _("project")
        verbose_name_plural = _("projects")
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                Lower("name"), "owner", name="projects_project_owner_name_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(key__regex=r"^[A-Z0-9]{2,10}$"),
                name="projects_project_key_format",
            ),
            models.CheckConstraint(
                condition=models.Q(name__regex=r"\S"),
                name="projects_project_name_not_blank",
            ),
        ]
        indexes = [models.Index(fields=["owner", "is_archived"])]

    def __str__(self) -> str:
        return f"{self.key} {self.name}"


class ProjectMember(AbstractBaseModel):
    project = models.ForeignKey(
        Project, on_delete=models.CASCADE, related_name="members"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="project_memberships",
    )
    role = models.CharField(max_length=10, choices=Role.choices, default=Role.MEMBER)

    class Meta:
        verbose_name = _("project member")
        verbose_name_plural = _("project members")
        ordering = ["created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["project", "user"], name="projects_member_unique"
            ),
            models.UniqueConstraint(
                fields=["project"],
                condition=models.Q(role="owner"),
                name="projects_member_single_owner",
            ),
            models.CheckConstraint(
                condition=models.Q(role__in=["owner", "manager", "member"]),
                name="projects_member_role_valid",
            ),
        ]
        indexes = [models.Index(fields=["user", "role"])]

    def __str__(self) -> str:
        return f"{self.user} in {self.project.key} as {self.role}"
