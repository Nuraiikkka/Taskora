from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.decorators import rate_limit
from apps.core.mixins import FilterSerializerMixin
from apps.projects.mixins import ProjectObjectMixin
from apps.projects.models import ROLE_LEVEL, ProjectMember, Role
from apps.projects.permissions import (
    IsProjectManager,
    IsProjectMember,
    IsProjectOwner,
    get_role,
)
from apps.projects.serializers import (
    MemberAddSerializer,
    MemberFilterSerializer,
    MemberListSerializer,
    MemberRoleSerializer,
    ProjectCreateSerializer,
    ProjectDetailSerializer,
    ProjectExportSerializer,
    ProjectFilterSerializer,
    ProjectListSerializer,
    ProjectUpdateSerializer,
    TransferOwnershipSerializer,
)
from apps.projects.services import transfer_ownership, visible_projects
from apps.users.permissions import IsEmailVerified


class ProjectListCreateView(FilterSerializerMixin, GenericAPIView):
    permission_classes = [IsEmailVerified]
    filter_serializer_class = ProjectFilterSerializer

    def get(self, request: Request) -> Response:
        params = self.get_filters()
        queryset = visible_projects(request.user)
        if search := params.get("search"):
            queryset = queryset.filter(
                Q(name__icontains=search) | Q(key__icontains=search)
            )
        if "role" in params:
            queryset = queryset.filter(my_role=params["role"])
        if "is_archived" in params:
            queryset = queryset.filter(is_archived=params["is_archived"])
        queryset = queryset.order_by(params["ordering"])
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(ProjectListSerializer(page, many=True).data)

    @rate_limit("project_create")
    def post(self, request: Request) -> Response:
        serializer = ProjectCreateSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        project = serializer.save()
        project = visible_projects(request.user).get(pk=project.pk)
        return Response(
            ProjectDetailSerializer(project).data, status=status.HTTP_201_CREATED
        )


class ProjectDetailView(ProjectObjectMixin, APIView):
    permission_by_method = {
        "GET": IsProjectMember,
        "PATCH": IsProjectManager,
        "DELETE": IsProjectOwner,
    }

    def get(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        return Response(ProjectDetailSerializer(project).data)

    def patch(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        serializer = ProjectUpdateSerializer(project, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        project = visible_projects(request.user).get(pk=pk)
        return Response(ProjectDetailSerializer(project).data)

    def delete(self, request: Request, pk: int) -> Response:
        self.get_project(pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberListCreateView(FilterSerializerMixin, ProjectObjectMixin, APIView):
    permission_by_method = {"GET": IsProjectMember, "POST": IsProjectManager}
    filter_serializer_class = MemberFilterSerializer

    def get(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        params = self.get_filters()
        members = ProjectMember.objects.filter(project=project).select_related(
            "user", "user__profile"
        )
        if "role" in params:
            members = members.filter(role=params["role"])
        if search := params.get("search"):
            members = members.filter(
                Q(user__email__icontains=search)
                | Q(user__profile__first_name__icontains=search)
                | Q(user__profile__last_name__icontains=search)
            )
        return Response(MemberListSerializer(members, many=True).data)

    def post(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        serializer = MemberAddSerializer(
            data=request.data, context={"request": request, "project": project}
        )
        serializer.is_valid(raise_exception=True)
        member = serializer.save()
        return Response(
            MemberListSerializer(member).data, status=status.HTTP_201_CREATED
        )


class MemberDetailView(ProjectObjectMixin, APIView):
    permission_by_method = {"PATCH": IsProjectOwner, "DELETE": IsProjectMember}

    def patch(self, request: Request, pk: int, member_id: int) -> Response:
        project = self.get_project(pk)
        member = get_object_or_404(
            ProjectMember.objects.select_related("user", "user__profile"),
            pk=member_id,
            project=project,
        )
        serializer = MemberRoleSerializer(member, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request: Request, pk: int, member_id: int) -> Response:
        project = self.get_project(pk)
        member = get_object_or_404(ProjectMember, pk=member_id, project=project)
        if member.role == Role.OWNER:
            raise PermissionDenied(_("The owner cannot be removed."))
        if member.user_id != request.user.id:
            my_role = get_role(request.user, project)
            if ROLE_LEVEL[my_role] < ROLE_LEVEL[Role.MANAGER] or (
                ROLE_LEVEL[my_role] <= ROLE_LEVEL[member.role]
            ):
                raise PermissionDenied(_("You cannot remove this member."))
        member.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransferOwnershipView(ProjectObjectMixin, APIView):
    permission_by_method = {"POST": IsProjectOwner}

    def post(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        serializer = TransferOwnershipSerializer(
            data=request.data, context={"project": project}
        )
        serializer.is_valid(raise_exception=True)
        transfer_ownership(project, serializer.validated_data["member"])
        project = visible_projects(request.user).get(pk=pk)
        return Response(ProjectDetailSerializer(project).data)


class ProjectExportView(ProjectObjectMixin, APIView):
    permission_by_method = {"POST": IsProjectManager}

    @rate_limit("project_export")
    def post(self, request: Request, pk: int) -> Response:
        project = self.get_project(pk)
        serializer = ProjectExportSerializer(
            data={}, context={"request": request, "project": project}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_202_ACCEPTED)
