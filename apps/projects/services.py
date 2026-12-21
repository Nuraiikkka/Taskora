from typing import Any

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, QuerySet, Subquery
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from apps.core.locks import redis_lock
from apps.projects.cache import forget_project_roles
from apps.projects.models import Project, ProjectMember, Role


def visible_projects(user: Any) -> QuerySet[Project]:
    """Projects the user belongs to, annotated with my_role and members_count."""
    membership = ProjectMember.objects.filter(project=OuterRef("pk"), user=user)
    return (
        Project.objects.filter(Exists(membership))
        .select_related("owner")
        .annotate(
            my_role=Subquery(membership.values("role")[:1]),
            members_count=Count("members"),
        )
        .order_by("-created_at", "-id")
    )


@transaction.atomic
def create_project(owner: Any, data: dict[str, Any]) -> Project:
    project = Project.objects.create(owner=owner, **data)
    ProjectMember.objects.create(project=project, user=owner, role=Role.OWNER)
    return project


def transfer_ownership(project: Project, new_owner_member: ProjectMember) -> None:
    with redis_lock(f"project:{project.pk}:ownership"):
        _transfer_ownership(project, new_owner_member)


@transaction.atomic
def _transfer_ownership(project: Project, new_owner_member: ProjectMember) -> None:
    new_owner_member = ProjectMember.objects.select_for_update().get(
        pk=new_owner_member.pk
    )
    if new_owner_member.role == Role.OWNER:
        raise ValidationError(_("This user is already the owner."))
    ProjectMember.objects.filter(project=project, role=Role.OWNER).update(
        role=Role.MANAGER
    )
    new_owner_member.role = Role.OWNER
    new_owner_member.save(update_fields=["role", "updated_at"])
    project.owner = new_owner_member.user
    project.save(update_fields=["owner", "updated_at"])
    forget_project_roles(project.pk)
