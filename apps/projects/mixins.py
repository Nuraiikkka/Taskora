from typing import Any

from django.shortcuts import get_object_or_404
from rest_framework.permissions import BasePermission

from apps.projects.models import Project
from apps.projects.services import visible_projects
from apps.users.permissions import IsEmailVerified


class ProjectObjectMixin:
    """Load a project the user belongs to and check the role for the HTTP method."""

    permission_by_method: dict[str, type[BasePermission]] = {}

    def get_permissions(self) -> list[BasePermission]:
        permissions = [IsEmailVerified()]
        role_permission = self.permission_by_method.get(self.request.method)
        if role_permission is not None:
            permissions.append(role_permission())
        return permissions

    def get_project(self, pk: int) -> Project:
        project = get_object_or_404(visible_projects(self.request.user), pk=pk)
        self.check_object_permissions(self.request, project)
        return project

    def get_serializer_context(self) -> dict[str, Any]:
        return {"request": self.request}
