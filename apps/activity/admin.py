from django.contrib import admin

from apps.activity.models import ActivityLog, Notification


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("id", "verb", "project", "actor", "task", "created_at")
    list_filter = ("verb", "project", "created_at")
    search_fields = ("actor__email", "task__title", "project__key")
    list_select_related = ("project", "actor", "task")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("project", "actor", "task", "sprint")
    date_hierarchy = "created_at"


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("id", "recipient", "activity", "is_read", "created_at")
    list_filter = ("is_read", "created_at")
    search_fields = ("recipient__email",)
    list_select_related = ("recipient", "activity")
    readonly_fields = ("created_at", "updated_at", "read_at")
    autocomplete_fields = ("recipient", "activity")
