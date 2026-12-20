from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.projects.models import ROLE_LEVEL, Project, ProjectMember, Role


def get_role(user: Any, project: Project) -> str | None:
    """Return the user's role in the project (uses the my_role annotation)."""
    if hasattr(project, "my_role"):
        return project.my_role
    return (
        ProjectMember.objects.filter(project=project, user=user)
        .values_list("role", flat=True)
        .first()
    )


def has_min_role(user: Any, project: Project, min_role: str) -> bool:
    role = get_role(user, project)
    return role is not None and ROLE_LEVEL[role] >= ROLE_LEVEL[min_role]


class ProjectRolePermission(BasePermission):
    min_role: str = Role.MEMBER
    message = _("You do not have permission for this project.")

    def has_object_permission(self, request: Request, view: Any, obj: Project) -> bool:
        return has_min_role(request.user, obj, self.min_role)


class IsProjectMember(ProjectRolePermission):
    min_role = Role.MEMBER


class IsProjectManager(ProjectRolePermission):
    min_role = Role.MANAGER
    message = _("Only managers and the owner can do this.")


class IsProjectOwner(ProjectRolePermission):
    min_role = Role.OWNER
    message = _("Only the project owner can do this.")
