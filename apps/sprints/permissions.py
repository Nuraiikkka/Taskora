from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.projects.models import Role
from apps.projects.permissions import has_min_role
from apps.sprints.models import Sprint


class IsSprintMember(BasePermission):
    message = _("You are not a member of this project.")

    def has_object_permission(self, request: Request, view: Any, obj: Sprint) -> bool:
        return has_min_role(request.user, obj.project, Role.MEMBER)


class IsSprintManager(BasePermission):
    message = _("Only managers and the owner can manage sprints.")

    def has_object_permission(self, request: Request, view: Any, obj: Sprint) -> bool:
        return has_min_role(request.user, obj.project, Role.MANAGER)
