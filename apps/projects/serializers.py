import re
from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.core.fields import OptionalBooleanField
from apps.core.utils import enqueue_after_commit
from apps.projects.models import Project, ProjectMember, Role
from apps.projects.permissions import get_role
from apps.projects.services import create_project
from apps.projects.tasks import send_project_export
from apps.users.models import User

KEY_PATTERN = re.compile(r"^[A-Z0-9]{2,10}$")
ASSIGNABLE_ROLES = [Role.MANAGER.value, Role.MEMBER.value]


def full_name(user: User) -> str:
    profile = getattr(user, "profile", None)
    if profile is None:
        return ""
    return f"{profile.first_name} {profile.last_name}".strip()


class ProjectFilterSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=Role.choices, required=False)
    is_archived = OptionalBooleanField(required=False)
    ordering = serializers.ChoiceField(
        choices=["created_at", "-created_at", "name", "-name"],
        default="-created_at",
    )


class ProjectListSerializer(serializers.ModelSerializer):
    my_role = serializers.CharField(read_only=True)
    members_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "key",
            "is_archived",
            "my_role",
            "members_count",
            "created_at",
        ]
        read_only_fields = fields


class ProjectDetailSerializer(serializers.ModelSerializer):
    my_role = serializers.CharField(read_only=True)
    members_count = serializers.IntegerField(read_only=True)
    owner = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "name",
            "key",
            "description",
            "is_archived",
            "owner",
            "my_role",
            "members_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_owner(self, obj: Project) -> dict[str, Any]:
        return {"id": obj.owner_id, "email": obj.owner.email}


class ProjectCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)
    key = serializers.CharField(max_length=10)
    description = serializers.CharField(required=False, allow_blank=True)

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        owner = self.context["request"].user
        if Project.objects.filter(owner=owner, name__iexact=value).exists():
            raise serializers.ValidationError(
                _("You already have a project with this name.")
            )
        return value

    def validate_key(self, value: str) -> str:
        value = value.upper()
        if not KEY_PATTERN.match(value):
            raise serializers.ValidationError(
                _("Key must have 2-10 letters or digits.")
            )
        if Project.objects.filter(key=value).exists():
            raise serializers.ValidationError(_("This key is already used."))
        return value

    def create(self, validated_data: dict[str, Any]) -> Project:
        return create_project(self.context["request"].user, validated_data)


class ProjectUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ["name", "description", "is_archived"]

    def validate_name(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError(_("Name cannot be blank."))
        duplicates = Project.objects.filter(
            owner=self.instance.owner, name__iexact=value
        ).exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise serializers.ValidationError(
                _("The owner already has a project with this name.")
            )
        return value


class MemberFilterSerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True)
    role = serializers.ChoiceField(choices=Role.choices, required=False)


class MemberListSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()

    class Meta:
        model = ProjectMember
        fields = ["id", "user", "role", "created_at"]
        read_only_fields = fields

    def get_user(self, obj: ProjectMember) -> dict[str, Any]:
        return {
            "id": obj.user_id,
            "email": obj.user.email,
            "full_name": full_name(obj.user),
        }


class MemberAddSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES, default=Role.MEMBER)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        project: Project = self.context["project"]
        user = User.objects.filter(email__iexact=attrs["email"], is_active=True).first()
        if user is None:
            raise serializers.ValidationError(
                {"email": _("User with this email was not found.")}
            )
        if ProjectMember.objects.filter(project=project, user=user).exists():
            raise serializers.ValidationError({"email": _("User is already a member.")})
        if (
            attrs["role"] == Role.MANAGER
            and get_role(self.context["request"].user, project) != Role.OWNER
        ):
            raise serializers.ValidationError(
                {"role": _("Only the owner can add managers.")}
            )
        attrs["user"] = user
        return attrs

    @transaction.atomic
    def create(self, validated_data: dict[str, Any]) -> ProjectMember:
        project: Project = self.context["project"]
        member = ProjectMember.objects.create(
            project=project,
            user=validated_data["user"],
            role=validated_data["role"],
        )
        log_activity(
            project,
            self.context["request"].user,
            Verb.MEMBER_ADDED,
            payload={"member_email": member.user.email, "role": member.role},
            notify=[member.user_id],
        )
        return member


class MemberRoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ASSIGNABLE_ROLES)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if self.instance.role == Role.OWNER:
            raise serializers.ValidationError(
                {"role": _("The owner role cannot be changed.")}
            )
        return attrs

    def update(self, instance: ProjectMember, validated_data: dict[str, Any]):
        instance.role = validated_data["role"]
        instance.save(update_fields=["role", "updated_at"])
        return instance

    def to_representation(self, instance: ProjectMember) -> dict[str, Any]:
        return MemberListSerializer(instance).data


class TransferOwnershipSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        member = (
            ProjectMember.objects.select_related("user")
            .filter(project=self.context["project"], user_id=attrs["user_id"])
            .first()
        )
        if member is None:
            raise serializers.ValidationError(
                {"user_id": _("User is not a member of this project.")}
            )
        if member.role == Role.OWNER:
            raise serializers.ValidationError(
                {"user_id": _("This user is already the owner.")}
            )
        attrs["member"] = member
        return attrs


class ProjectExportSerializer(serializers.Serializer):
    def save(self, **kwargs: Any) -> None:
        user = self.context["request"].user
        enqueue_after_commit(send_project_export, self.context["project"].pk, user.pk)

    def to_representation(self, instance: Any) -> dict[str, Any]:
        return {
            "detail": _("The export will be sent to your email."),
            "email": self.context["request"].user.email,
        }
