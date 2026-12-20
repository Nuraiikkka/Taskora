from typing import Any

from django.utils import timezone
from rest_framework import serializers

from apps.activity.cache import forget_unread
from apps.activity.models import ActivityLog, Notification, Verb
from apps.activity.services import render_message
from apps.core.fields import OptionalBooleanField
from apps.core.utils import user_brief


class ActivityFilterSerializer(serializers.Serializer):
    verb = serializers.ChoiceField(choices=Verb.choices, required=False)
    actor = serializers.IntegerField(required=False)
    task = serializers.IntegerField(required=False)
    date_from = serializers.DateField(required=False)
    date_to = serializers.DateField(required=False)


class ActivityListSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    message = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = [
            "id", "verb", "actor", "task", "sprint", "payload", "message",
            "created_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_actor(self, obj: ActivityLog) -> dict[str, Any] | None:
        return user_brief(obj.actor)

    def get_message(self, obj: ActivityLog) -> str:
        return render_message(obj)


class TaskHistorySerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    message = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = ["id", "verb", "actor", "payload", "message", "created_at"]
        read_only_fields = fields

    def get_actor(self, obj: ActivityLog) -> dict[str, Any] | None:
        return user_brief(obj.actor)

    def get_message(self, obj: ActivityLog) -> str:
        return render_message(obj)


class NotificationFilterSerializer(serializers.Serializer):
    is_read = OptionalBooleanField(required=False)


class NotificationListSerializer(serializers.ModelSerializer):
    activity = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = ["id", "is_read", "read_at", "activity", "created_at"]
        read_only_fields = fields

    def get_activity(self, obj: Notification) -> dict[str, Any]:
        activity = obj.activity
        return {
            "id": activity.id,
            "verb": activity.verb,
            "project": activity.project_id,
            "task": activity.task_id,
            "sprint": activity.sprint_id,
            "message": render_message(activity),
        }


class NotificationReadSerializer(serializers.Serializer):
    def update(self, instance: Notification, validated_data: dict[str, Any]):
        if not instance.is_read:
            instance.is_read = True
            instance.read_at = timezone.now()
            instance.save(update_fields=["is_read", "read_at", "updated_at"])
            forget_unread([instance.recipient_id])
        return instance

    def to_representation(self, instance: Notification) -> dict[str, Any]:
        return {
            "id": instance.id,
            "is_read": instance.is_read,
            "read_at": instance.read_at,
        }


class MarkAllReadSerializer(serializers.Serializer):
    def save(self, **kwargs: Any) -> int:
        now = timezone.now()
        self.updated = Notification.objects.filter(
            recipient=self.context["request"].user, is_read=False
        ).update(is_read=True, read_at=now, updated_at=now)
        forget_unread([self.context["request"].user.id])
        return self.updated

    def to_representation(self, instance: Any) -> dict[str, Any]:
        return {"updated": self.updated}


class UnreadCountSerializer(serializers.Serializer):
    count = serializers.IntegerField(read_only=True)
