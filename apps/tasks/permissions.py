from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.projects.models import Project, Role
from apps.projects.permissions import has_min_role
from apps.tasks.models import Attachment, Comment, Label, Task


def project_of(obj: Any) -> Project:
    if isinstance(obj, Task | Label):
        return obj.project
    if isinstance(obj, Comment | Attachment):
        return obj.task.project
    raise TypeError(f"Unsupported object: {type(obj)!r}")


def author_id_of(obj: Any) -> int | None:
    return getattr(obj, "author_id", None) or getattr(obj, "uploaded_by_id", None)


class IsProjectMemberOfObject(BasePermission):
    message = _("You are not a member of this project.")

    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        return has_min_role(request.user, project_of(obj), Role.MEMBER)


class IsManagerOfObject(BasePermission):
    message = _("Only managers and the owner can do this.")

    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        return has_min_role(request.user, project_of(obj), Role.MANAGER)


class CanEditTask(BasePermission):
    message = _("Only the reporter, the assignee or a manager can change this task.")

    def has_object_permission(self, request: Request, view: Any, obj: Task) -> bool:
        user_id = request.user.id
        if user_id in (obj.reporter_id, obj.assignee_id):
            return has_min_role(request.user, obj.project, Role.MEMBER)
        return has_min_role(request.user, obj.project, Role.MANAGER)


class CanDeleteTask(BasePermission):
    message = _("Only the reporter or a manager can delete this task.")

    def has_object_permission(self, request: Request, view: Any, obj: Task) -> bool:
        if request.user.id == obj.reporter_id:
            return has_min_role(request.user, obj.project, Role.MEMBER)
        return has_min_role(request.user, obj.project, Role.MANAGER)


class IsAuthorOfObject(BasePermission):
    message = _("Only the author can do this.")

    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        return author_id_of(obj) == request.user.id


class IsAuthorOrManager(BasePermission):
    message = _("Only the author or a manager can do this.")

    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        if author_id_of(obj) == request.user.id:
            return has_min_role(request.user, project_of(obj), Role.MEMBER)
        return has_min_role(request.user, project_of(obj), Role.MANAGER)
