from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework.permissions import BasePermission
from rest_framework.request import Request

from apps.activity.models import Notification


class IsNotificationRecipient(BasePermission):
    message = _("This notification belongs to another user.")

    def has_object_permission(
        self, request: Request, view: Any, obj: Notification
    ) -> bool:
        return obj.recipient_id == request.user.id
