from django.contrib import admin

from apps.tasks.models import Attachment, Comment, Label, Task


class CommentInline(admin.TabularInline):
    model = Comment
    extra = 0
    autocomplete_fields = ("author",)


class AttachmentInline(admin.TabularInline):
    model = Attachment
    extra = 0
    autocomplete_fields = ("uploaded_by",)


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = (
        "ref_display", "title", "status", "priority", "assignee", "due_date",
        "created_at",
    )  # fmt: skip
    list_filter = ("status", "priority", "project", "created_at")
    search_fields = ("title", "description", "project__key", "assignee__email")
    list_select_related = ("project", "assignee")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("project", "assignee", "reporter")
    filter_horizontal = ("labels",)
    date_hierarchy = "created_at"
    inlines = [CommentInline, AttachmentInline]

    @admin.display(description="Ref", ordering="number")
    def ref_display(self, obj: Task) -> str:
        return obj.ref


@admin.register(Label)
class LabelAdmin(admin.ModelAdmin):
    list_display = ("name", "color", "project", "created_at")
    list_filter = ("project",)
    search_fields = ("name", "project__key")
    list_select_related = ("project",)
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("project",)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("id", "task", "author", "created_at")
    list_filter = ("created_at",)
    search_fields = ("body", "author__email", "task__title")
    list_select_related = ("task", "author")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("task", "author")


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ("original_name", "task", "uploaded_by", "size", "created_at")
    list_filter = ("created_at",)
    search_fields = ("original_name", "task__title", "uploaded_by__email")
    list_select_related = ("task", "uploaded_by")
    readonly_fields = ("created_at", "updated_at", "size", "content_type")
    autocomplete_fields = ("task", "uploaded_by")
