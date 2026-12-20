from typing import Any

from django.db.models import Count
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.core.utils import user_brief
from apps.sprints.models import Sprint, SprintStatus, SprintTask
from apps.sprints.services import (
    add_tasks,
    close_sprint,
    start_sprint,
    tasks_in_open_sprints,
)
from apps.tasks.models import Status, Task


def _name_taken(project: Any, name: str, exclude_pk: int | None = None) -> bool:
    queryset = Sprint.objects.filter(project=project, name__iexact=name)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


def _check_dates(start_date: Any, end_date: Any) -> None:
    if end_date < start_date:
        raise serializers.ValidationError(
            {"end_date": _("End date cannot be before the start date.")}
        )


class SprintFilterSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=SprintStatus.choices, required=False)


class SprintListSerializer(serializers.ModelSerializer):
    tasks_count = serializers.IntegerField(read_only=True)
    done_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Sprint
        fields = [
            "id", "name", "status", "start_date", "end_date", "tasks_count",
            "done_count",
        ]  # fmt: skip
        read_only_fields = fields


class SprintDetailSerializer(serializers.ModelSerializer):
    tasks_count = serializers.IntegerField(read_only=True)
    done_count = serializers.IntegerField(read_only=True)
    completion_percent = serializers.SerializerMethodField()

    class Meta:
        model = Sprint
        fields = [
            "id", "project", "name", "goal", "status", "start_date", "end_date",
            "started_at", "closed_at", "tasks_count", "done_count",
            "completion_percent", "created_at", "updated_at",
        ]  # fmt: skip
        read_only_fields = fields

    def get_completion_percent(self, obj: Sprint) -> int:
        if not obj.tasks_count:
            return 0
        return round(obj.done_count * 100 / obj.tasks_count)


class ActiveSprintSerializer(SprintDetailSerializer):
    by_status = serializers.SerializerMethodField()

    class Meta(SprintDetailSerializer.Meta):
        fields = [*SprintDetailSerializer.Meta.fields, "by_status"]
        read_only_fields = fields

    def get_by_status(self, obj: Sprint) -> dict[str, int]:
        counts = dict.fromkeys(Status.values, 0)
        rows = (
            SprintTask.objects.filter(sprint=obj)
            .values("task__status")
            .annotate(total=Count("id"))
        )
        for row in rows:
            counts[row["task__status"]] = row["total"]
        return counts


class SprintCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    goal = serializers.CharField(required=False, allow_blank=True)
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        if _name_taken(self.context["project"], value):
            raise serializers.ValidationError(_("A sprint with this name exists."))
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.context["project"].is_archived:
            raise serializers.ValidationError(_("The project is archived."))
        _check_dates(attrs["start_date"], attrs["end_date"])
        return attrs

    def create(self, validated_data: dict[str, Any]) -> Sprint:
        return Sprint.objects.create(project=self.context["project"], **validated_data)


class SprintUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    goal = serializers.CharField(required=False, allow_blank=True)
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        if _name_taken(self.instance.project, value, self.instance.pk):
            raise serializers.ValidationError(_("A sprint with this name exists."))
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance.status == SprintStatus.CLOSED:
            raise serializers.ValidationError(_("A closed sprint cannot be changed."))
        _check_dates(
            attrs.get("start_date", self.instance.start_date),
            attrs.get("end_date", self.instance.end_date),
        )
        return attrs

    def update(self, instance: Sprint, validated_data: dict[str, Any]) -> Sprint:
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class SprintTaskListSerializer(serializers.ModelSerializer):
    task = serializers.SerializerMethodField()

    class Meta:
        model = SprintTask
        fields = ["id", "task", "was_completed", "created_at"]
        read_only_fields = fields

    def get_task(self, obj: SprintTask) -> dict[str, Any]:
        task = obj.task
        return {
            "id": task.id,
            "ref": task.ref,
            "title": task.title,
            "status": task.status,
            "priority": task.priority,
            "assignee": user_brief(task.assignee),
        }


class SprintAddTasksSerializer(serializers.Serializer):
    task_ids = serializers.ListField(
        child=serializers.IntegerField(), min_length=1, max_length=100
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        sprint: Sprint = self.instance
        if sprint.status == SprintStatus.CLOSED:
            raise serializers.ValidationError(
                _("Tasks cannot be added to a closed sprint.")
            )
        ids = set(attrs["task_ids"])
        tasks = list(
            Task.objects.filter(project=sprint.project, id__in=ids).select_related(
                "project", "assignee"
            )
        )
        if len(tasks) != len(ids):
            raise serializers.ValidationError(
                {"task_ids": _("Some tasks do not belong to this project.")}
            )
        busy = tasks_in_open_sprints(tasks, exclude=sprint)
        if busy:
            raise serializers.ValidationError(
                {
                    "task_ids": _("Tasks already in another open sprint: %(ids)s")
                    % {"ids": sorted(busy)}
                }
            )
        attrs["tasks"] = tasks
        return attrs

    def update(self, instance: Sprint, validated_data: dict[str, Any]) -> Sprint:
        self.added = add_tasks(
            instance, validated_data["tasks"], self.context["request"].user
        )
        return instance

    def to_representation(self, instance: Sprint) -> dict[str, Any]:
        return {"added": len(getattr(self, "added", []))}


class SprintStartSerializer(serializers.Serializer):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        sprint: Sprint = self.instance
        if sprint.status != SprintStatus.PLANNED:
            raise serializers.ValidationError(
                _("Only a planned sprint can be started.")
            )
        if Sprint.objects.filter(
            project=sprint.project, status=SprintStatus.ACTIVE
        ).exists():
            raise serializers.ValidationError(
                _("The project already has an active sprint.")
            )
        if not SprintTask.objects.filter(sprint=sprint).exists():
            raise serializers.ValidationError(
                _("Add tasks before starting the sprint.")
            )
        return attrs

    def update(self, instance: Sprint, validated_data: dict[str, Any]) -> Sprint:
        return start_sprint(instance, self.context["request"].user)

    def to_representation(self, instance: Sprint) -> dict[str, Any]:
        return {
            "id": instance.id,
            "status": instance.status,
            "started_at": instance.started_at,
        }


class SprintCloseSerializer(serializers.Serializer):
    move_unfinished_to = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        sprint: Sprint = self.instance
        if sprint.status != SprintStatus.ACTIVE:
            raise serializers.ValidationError(_("Only an active sprint can be closed."))
        target_id = attrs.get("move_unfinished_to")
        attrs["target"] = None
        if target_id is not None:
            target = Sprint.objects.filter(
                pk=target_id, project=sprint.project, status=SprintStatus.PLANNED
            ).first()
            if target is None:
                raise serializers.ValidationError(
                    {
                        "move_unfinished_to": _(
                            "Choose a planned sprint of this project."
                        )
                    }
                )
            attrs["target"] = target
        return attrs

    def update(self, instance: Sprint, validated_data: dict[str, Any]) -> Sprint:
        return close_sprint(
            instance, self.context["request"].user, validated_data["target"]
        )

    def to_representation(self, instance: Sprint) -> dict[str, Any]:
        return {
            "id": instance.id,
            "status": instance.status,
            "closed_at": instance.closed_at,
        }
