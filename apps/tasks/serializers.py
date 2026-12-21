from datetime import date
from pathlib import Path
from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.core.fields import OptionalBooleanField
from apps.core.utils import user_brief
from apps.projects.models import Project, ProjectMember
from apps.tasks.models import (
    ALLOWED_TRANSITIONS,
    Attachment,
    Comment,
    Label,
    Priority,
    Status,
    Task,
)
from apps.tasks.services import create_task

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".pdf", ".txt", ".md", ".csv",
    ".doc", ".docx", ".xls", ".xlsx", ".zip",
}  # fmt: skip
TASK_ORDERING = [
    "created_at", "-created_at", "due_date", "-due_date", "priority", "-priority",
    "title", "-title",
]  # fmt: skip


def check_assignee(project: Project, user_id: int | None) -> None:
    if user_id is None:
        return
    if not ProjectMember.objects.filter(project=project, user_id=user_id).exists():
        raise serializers.ValidationError(
            {"assignee_id": _("Assignee must be a member of the project.")}
        )


def get_project_labels(project: Project, label_ids: list[int]) -> list[Label]:
    labels = list(Label.objects.filter(project=project, id__in=label_ids))
    if len(labels) != len(set(label_ids)):
        raise serializers.ValidationError(
            {"label_ids": _("Some labels do not belong to this project.")}
        )
    return labels


def check_not_archived(project: Project) -> None:
    if project.is_archived:
        raise serializers.ValidationError(_("The project is archived."))


class LabelBriefSerializer(serializers.ModelSerializer):
    class Meta:
        model = Label
        fields = ["id", "name", "color"]
        read_only_fields = fields


class TaskFilterSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ListField(
        child=serializers.ChoiceField(choices=Status.choices), required=False
    )
    priority = serializers.ListField(
        child=serializers.ChoiceField(choices=Priority.choices), required=False
    )
    assignee = serializers.CharField(required=False)
    label = serializers.IntegerField(required=False)
    due_before = serializers.DateField(required=False)
    due_after = serializers.DateField(required=False)
    overdue = OptionalBooleanField(required=False)
    ordering = serializers.ChoiceField(choices=TASK_ORDERING, default="-created_at")

    def validate_assignee(self, value: str) -> str | int:
        if value in ("me", "none"):
            return value
        if value.isdigit():
            return int(value)
        raise serializers.ValidationError(_("Use a user id, 'me' or 'none'."))


class MyTaskFilterSerializer(serializers.Serializer):
    status = serializers.ListField(
        child=serializers.ChoiceField(choices=Status.choices), required=False
    )
    overdue = OptionalBooleanField(required=False)
    ordering = serializers.ChoiceField(choices=TASK_ORDERING, default="due_date")


class TaskListSerializer(serializers.ModelSerializer):
    ref = serializers.CharField(read_only=True)
    assignee = serializers.SerializerMethodField()
    labels = LabelBriefSerializer(many=True, read_only=True)
    comments_count = serializers.IntegerField(read_only=True)
    attachments_count = serializers.IntegerField(read_only=True)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            "id", "ref", "number", "title", "status", "priority", "assignee",
            "labels", "due_date", "is_overdue", "comments_count",
            "attachments_count", "created_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_assignee(self, obj: Task) -> dict[str, Any] | None:
        return user_brief(obj.assignee)

    def get_is_overdue(self, obj: Task) -> bool:
        return bool(
            obj.due_date and obj.due_date < date.today() and obj.status != Status.DONE
        )


class MyTaskSerializer(TaskListSerializer):
    project = serializers.SerializerMethodField()

    class Meta(TaskListSerializer.Meta):
        fields = [*TaskListSerializer.Meta.fields, "project"]
        read_only_fields = fields

    def get_project(self, obj: Task) -> dict[str, Any]:
        return {"id": obj.project_id, "key": obj.project.key, "name": obj.project.name}


class BoardTaskSerializer(serializers.ModelSerializer):
    ref = serializers.CharField(read_only=True)
    assignee = serializers.SerializerMethodField()
    labels = LabelBriefSerializer(many=True, read_only=True)

    class Meta:
        model = Task
        fields = ["id", "ref", "title", "priority", "assignee", "labels", "due_date"]
        read_only_fields = fields

    def get_assignee(self, obj: Task) -> dict[str, Any] | None:
        return user_brief(obj.assignee)


class TaskDetailSerializer(serializers.ModelSerializer):
    ref = serializers.CharField(read_only=True)
    project = serializers.SerializerMethodField()
    assignee = serializers.SerializerMethodField()
    reporter = serializers.SerializerMethodField()
    labels = LabelBriefSerializer(many=True, read_only=True)
    comments_count = serializers.IntegerField(read_only=True)
    attachments_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Task
        fields = [
            "id", "ref", "number", "project", "title", "description", "status",
            "priority", "assignee", "reporter", "labels", "due_date",
            "comments_count", "attachments_count", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_project(self, obj: Task) -> dict[str, Any]:
        return {"id": obj.project_id, "key": obj.project.key, "name": obj.project.name}

    def get_assignee(self, obj: Task) -> dict[str, Any] | None:
        return user_brief(obj.assignee)

    def get_reporter(self, obj: Task) -> dict[str, Any] | None:
        return user_brief(obj.reporter)


class TaskCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255)
    description = serializers.CharField(required=False, allow_blank=True)
    priority = serializers.ChoiceField(
        choices=Priority.choices, default=Priority.MEDIUM
    )
    assignee_id = serializers.IntegerField(required=False, allow_null=True)
    due_date = serializers.DateField(required=False, allow_null=True)
    label_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Title cannot be blank."))
        return value

    def validate_due_date(self, value: date | None) -> date | None:
        if value is not None and value < date.today():
            raise serializers.ValidationError(_("Due date cannot be in the past."))
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        project: Project = self.context["project"]
        check_not_archived(project)
        check_assignee(project, attrs.get("assignee_id"))
        attrs["labels"] = get_project_labels(project, attrs.pop("label_ids"))
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Task:
        return create_task(
            self.context["project"], self.context["request"].user, validated_data
        )


class TaskUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(required=False, allow_blank=True)
    priority = serializers.ChoiceField(choices=Priority.choices, required=False)
    due_date = serializers.DateField(required=False, allow_null=True)
    label_ids = serializers.ListField(child=serializers.IntegerField(), required=False)

    def validate_title(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Title cannot be blank."))
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        check_not_archived(self.instance.project)
        if "label_ids" in attrs:
            attrs["labels"] = get_project_labels(
                self.instance.project, attrs.pop("label_ids")
            )
        return attrs

    @transaction.atomic
    def update(self, instance: Task, validated_data: dict[str, Any]) -> Task:
        labels = validated_data.pop("labels", None)
        changes: dict[str, list[Any]] = {}
        for field, value in validated_data.items():
            before = getattr(instance, field)
            if before != value:
                changes[field] = [
                    str(before) if before is not None else None,
                    str(value) if value is not None else None,
                ]
                setattr(instance, field, value)
        instance.save()
        if labels is not None:
            before_labels = sorted(label.name for label in instance.labels.all())
            instance.labels.set(labels)
            after_labels = sorted(label.name for label in labels)
            if before_labels != after_labels:
                changes["labels"] = [before_labels, after_labels]
        if changes:
            log_activity(
                instance.project,
                self.context["request"].user,
                Verb.TASK_UPDATED,
                task=instance,
                payload={"changes": changes},
                notify=[instance.assignee_id, instance.reporter_id],
            )
        return instance


class TaskStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Status.choices)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        check_not_archived(self.instance.project)
        current = self.instance.status
        if attrs["status"] not in ALLOWED_TRANSITIONS[current]:
            raise serializers.ValidationError(
                {
                    "status": _("Cannot move a task from %(old)s to %(new)s.")
                    % {"old": current, "new": attrs["status"]}
                }
            )
        return attrs

    @transaction.atomic
    def update(self, instance: Task, validated_data: dict[str, Any]) -> Task:
        old_status = instance.status
        instance.status = validated_data["status"]
        instance.save(update_fields=["status", "updated_at"])
        log_activity(
            instance.project,
            self.context["request"].user,
            Verb.TASK_STATUS_CHANGED,
            task=instance,
            payload={"from": old_status, "to": instance.status},
            notify=[instance.assignee_id, instance.reporter_id],
        )
        return instance


class TaskAssignSerializer(serializers.Serializer):
    assignee_id = serializers.IntegerField(allow_null=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        check_not_archived(self.instance.project)
        check_assignee(self.instance.project, attrs["assignee_id"])
        return attrs

    @transaction.atomic
    def update(self, instance: Task, validated_data: dict[str, Any]) -> Task:
        old_id = instance.assignee_id
        instance.assignee_id = validated_data["assignee_id"]
        instance.save(update_fields=["assignee", "updated_at"])
        if old_id != instance.assignee_id:
            log_activity(
                instance.project,
                self.context["request"].user,
                Verb.TASK_ASSIGNED,
                task=instance,
                payload={"from_id": old_id, "to_id": instance.assignee_id},
                notify=[instance.assignee_id, old_id, instance.reporter_id],
            )
        return instance


class CommentListSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()
    is_edited = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "is_edited", "created_at", "updated_at"]
        read_only_fields = fields

    def get_author(self, obj: Comment) -> dict[str, Any] | None:
        return user_brief(obj.author)

    def get_is_edited(self, obj: Comment) -> bool:
        return (obj.updated_at - obj.created_at).total_seconds() > 1


class CommentCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = ["body"]

    def validate_body(self, value: str) -> str:
        if not value.strip():
            raise serializers.ValidationError(_("Comment cannot be blank."))
        return value

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> Comment:
        task: Task = self.context["task"]
        author = self.context["request"].user
        comment = Comment.objects.create(task=task, author=author, **validated_data)
        log_activity(
            task.project,
            author,
            Verb.COMMENT_ADDED,
            task=task,
            notify=[task.assignee_id, task.reporter_id],
        )
        return comment

    def to_representation(self, instance: Comment) -> dict[str, Any]:
        return CommentListSerializer(instance).data


class CommentUpdateSerializer(CommentCreateSerializer):
    pass


class AttachmentListSerializer(serializers.ModelSerializer):
    uploaded_by = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    class Meta:
        model = Attachment
        fields = [
            "id", "original_name", "size", "content_type", "url", "uploaded_by",
            "created_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_uploaded_by(self, obj: Attachment) -> dict[str, Any] | None:
        return user_brief(obj.uploaded_by)

    def get_url(self, obj: Attachment) -> str:
        return obj.file.url


class AttachmentUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def validate_file(self, value: Any) -> Any:
        if value.size > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(_("File is larger than 5 MB."))
        if Path(value.name).suffix.lower() not in ALLOWED_EXTENSIONS:
            raise serializers.ValidationError(_("This file type is not allowed."))
        return value

    def create(self, validated_data: dict[str, Any]) -> Attachment:
        upload = validated_data["file"]
        return Attachment.objects.create(
            task=self.context["task"],
            uploaded_by=self.context["request"].user,
            file=upload,
            original_name=Path(upload.name).name[:255],
            size=upload.size,
            content_type=getattr(upload, "content_type", "") or "",
        )

    def to_representation(self, instance: Attachment) -> dict[str, Any]:
        return AttachmentListSerializer(instance).data


class LabelListSerializer(serializers.ModelSerializer):
    tasks_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Label
        fields = ["id", "name", "color", "tasks_count"]
        read_only_fields = fields


class LabelCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=50)
    color = serializers.RegexField(r"^#[0-9A-Fa-f]{6}$", default="#6B7280")

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        if Label.objects.filter(
            project=self.context["project"], name__iexact=value
        ).exists():
            raise serializers.ValidationError(_("This label already exists."))
        return value

    def create(self, validated_data: dict[str, Any]) -> Label:
        return Label.objects.create(project=self.context["project"], **validated_data)

    def to_representation(self, instance: Label) -> dict[str, Any]:
        return LabelBriefSerializer(instance).data


class LabelUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=50, required=False)
    color = serializers.RegexField(r"^#[0-9A-Fa-f]{6}$", required=False)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        duplicates = Label.objects.filter(
            project=self.instance.project, name__iexact=value
        ).exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(_("This label already exists."))
        return value

    def update(self, instance: Label, validated_data: dict[str, Any]) -> Label:
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance

    def to_representation(self, instance: Label) -> dict[str, Any]:
        return LabelBriefSerializer(instance).data
