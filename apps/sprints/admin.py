from django.contrib import admin

from apps.sprints.models import Sprint, SprintTask


class SprintTaskInline(admin.TabularInline):
    model = SprintTask
    extra = 0
    autocomplete_fields = ("task", "added_by")
    readonly_fields = ("was_completed",)


@admin.register(Sprint)
class SprintAdmin(admin.ModelAdmin):
    list_display = ("name", "project", "status", "start_date", "end_date")
    list_filter = ("status", "project", "start_date")
    search_fields = ("name", "goal", "project__key")
    list_select_related = ("project",)
    readonly_fields = ("started_at", "closed_at", "created_at", "updated_at")
    autocomplete_fields = ("project",)
    date_hierarchy = "start_date"
    inlines = [SprintTaskInline]


@admin.register(SprintTask)
class SprintTaskAdmin(admin.ModelAdmin):
    list_display = ("sprint", "task", "was_completed", "added_by", "created_at")
    list_filter = ("was_completed", "sprint__status")
    search_fields = ("sprint__name", "task__title")
    list_select_related = ("sprint", "task", "added_by")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("sprint", "task", "added_by")
