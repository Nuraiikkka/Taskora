from typing import Any

from django.db.models import Model, QuerySet
from django.shortcuts import get_object_or_404
from rest_framework.permissions import BasePermission

from apps.users.permissions import IsEmailVerified


class ScopedObjectMixin:
    """Fetch an object from a user-scoped queryset and check per-method permissions."""

    permission_by_method: dict[str, type[BasePermission]] = {}

    def get_permissions(self) -> list[BasePermission]:
        permissions = [IsEmailVerified()]
        extra = self.permission_by_method.get(self.request.method)
        if extra is not None:
            permissions.append(extra())
        return permissions

    def get_scoped_object(self, queryset: QuerySet, **lookup: Any) -> Model:
        obj = get_object_or_404(queryset, **lookup)
        self.check_object_permissions(self.request, obj)
        return obj
