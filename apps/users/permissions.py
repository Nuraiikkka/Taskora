from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request


class IsEmailVerified(BasePermission):
    message = _("Email is not verified.")

    def has_permission(self, request: Request, view: Any) -> bool:
        user = request.user
        return bool(user and user.is_authenticated and user.is_email_verified)


class IsSelfOrAdmin(BasePermission):
    def has_object_permission(self, request: Request, view: Any, obj: Any) -> bool:
        return request.user.is_staff or obj == request.user
