from django.contrib import admin

from apps.projects.models import Project, ProjectMember


class ProjectMemberInline(admin.TabularInline):
    model = ProjectMember
    extra = 0
    autocomplete_fields = ("user",)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("key", "name", "owner", "is_archived", "created_at")
    list_filter = ("is_archived", "created_at")
    search_fields = ("key", "name", "owner__email")
    list_select_related = ("owner",)
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("owner",)
    inlines = [ProjectMemberInline]


@admin.register(ProjectMember)
class ProjectMemberAdmin(admin.ModelAdmin):
    list_display = ("project", "user", "role", "created_at")
    list_filter = ("role",)
    search_fields = ("project__key", "project__name", "user__email")
    list_select_related = ("project", "user")
    readonly_fields = ("created_at", "updated_at")
    autocomplete_fields = ("project", "user")
