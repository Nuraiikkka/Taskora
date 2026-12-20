from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.decorators import rate_limit
from apps.core.mixins import FilterSerializerMixin
from apps.projects.mixins import ProjectObjectMixin
from apps.projects.permissions import IsProjectManager, IsProjectMember
from apps.sprints.cache import get_active_sprint, set_active_sprint
from apps.sprints.models import SprintStatus, SprintTask
from apps.sprints.permissions import IsSprintManager, IsSprintMember
from apps.sprints.serializers import (
    ActiveSprintSerializer,
    SprintAddTasksSerializer,
    SprintCloseSerializer,
    SprintCreateSerializer,
    SprintDetailSerializer,
    SprintFilterSerializer,
    SprintListSerializer,
    SprintStartSerializer,
    SprintTaskListSerializer,
    SprintUpdateSerializer,
)
from apps.sprints.services import delete_sprint, remove_task, visible_sprints
from apps.tasks.mixins import ScopedObjectMixin


class ProjectSprintListCreateView(
    FilterSerializerMixin, ProjectObjectMixin, GenericAPIView
):
    permission_by_method = {"GET": IsProjectMember, "POST": IsProjectManager}
    filter_serializer_class = SprintFilterSerializer

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        queryset = visible_sprints(request.user).filter(project=project)
        if "status" in (params := self.get_filters()):
            queryset = queryset.filter(status=params["status"])
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(SprintListSerializer(page, many=True).data)

    def post(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        serializer = SprintCreateSerializer(
            data=request.data, context={"project": project}
        )
        serializer.is_valid(raise_exception=True)
        sprint = serializer.save()
        sprint = visible_sprints(request.user).get(pk=sprint.pk)
        return Response(
            SprintDetailSerializer(sprint).data, status=status.HTTP_201_CREATED
        )


class ActiveSprintView(ProjectObjectMixin, APIView):
    permission_by_method = {"GET": IsProjectMember}

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        data = get_active_sprint(project.pk)
        if data is None:
            sprint = (
                visible_sprints(request.user)
                .filter(project=project, status=SprintStatus.ACTIVE)
                .first()
            )
            data = ActiveSprintSerializer(sprint).data if sprint else {}
            set_active_sprint(project.pk, data)
        if not data:
            raise NotFound(_("There is no active sprint."))
        return Response(data)


class SprintDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {
        "GET": IsSprintMember,
        "PATCH": IsSprintManager,
        "DELETE": IsSprintManager,
    }

    def get(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        return Response(SprintDetailSerializer(sprint).data)

    def patch(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        serializer = SprintUpdateSerializer(sprint, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        sprint = visible_sprints(request.user).get(pk=pk)
        return Response(SprintDetailSerializer(sprint).data)

    def delete(self, request: Request, pk: int) -> Response:
        delete_sprint(self.get_scoped_object(visible_sprints(request.user), pk=pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class SprintTasksView(ScopedObjectMixin, APIView):
    permission_by_method = {"GET": IsSprintMember, "POST": IsSprintManager}

    def get(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        entries = SprintTask.objects.filter(sprint=sprint).select_related(
            "task__assignee__profile", "task__project"
        )
        return Response(SprintTaskListSerializer(entries, many=True).data)

    @rate_limit("sprint_action")
    def post(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        serializer = SprintAddTasksSerializer(
            sprint, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SprintTaskDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {"DELETE": IsSprintManager}

    def delete(self, request: Request, pk: int, task_id: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        entry = get_object_or_404(
            SprintTask.objects.select_related("task"), sprint=sprint, task_id=task_id
        )
        remove_task(sprint, entry, request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SprintStartView(ScopedObjectMixin, APIView):
    permission_by_method = {"POST": IsSprintManager}

    @rate_limit("sprint_action")
    def post(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        serializer = SprintStartSerializer(
            sprint, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class SprintCloseView(ScopedObjectMixin, APIView):
    permission_by_method = {"POST": IsSprintManager}

    @rate_limit("sprint_action")
    def post(self, request: Request, pk: int) -> Response:
        sprint = self.get_scoped_object(visible_sprints(request.user), pk=pk)
        serializer = SprintCloseSerializer(
            sprint, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)
