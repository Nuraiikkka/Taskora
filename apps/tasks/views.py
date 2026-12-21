from django.db import transaction
from django.db.models import Count
from rest_framework import status
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.activity.models import Verb
from apps.activity.services import log_activity
from apps.core.decorators import rate_limit
from apps.core.mixins import FilterSerializerMixin
from apps.core.utils import enqueue_after_commit
from apps.projects.mixins import ProjectObjectMixin
from apps.projects.permissions import IsProjectManager, IsProjectMember
from apps.tasks.cache import get_board, set_board
from apps.tasks.mixins import ScopedObjectMixin
from apps.tasks.models import Label, Status
from apps.tasks.permissions import (
    CanDeleteTask,
    CanEditTask,
    IsAuthorOfObject,
    IsAuthorOrManager,
    IsManagerOfObject,
    IsProjectMemberOfObject,
)
from apps.tasks.serializers import (
    AttachmentListSerializer,
    AttachmentUploadSerializer,
    BoardTaskSerializer,
    CommentCreateSerializer,
    CommentListSerializer,
    CommentUpdateSerializer,
    LabelCreateSerializer,
    LabelListSerializer,
    LabelUpdateSerializer,
    MyTaskFilterSerializer,
    MyTaskSerializer,
    TaskAssignSerializer,
    TaskCreateSerializer,
    TaskDetailSerializer,
    TaskFilterSerializer,
    TaskListSerializer,
    TaskStatusSerializer,
    TaskUpdateSerializer,
)
from apps.tasks.services import (
    apply_task_filters,
    visible_attachments,
    visible_comments,
    visible_labels,
    visible_tasks,
)
from apps.tasks.tasks import delete_attachment_file
from apps.users.permissions import IsEmailVerified


class ProjectTaskListCreateView(
    FilterSerializerMixin, ProjectObjectMixin, GenericAPIView
):
    permission_by_method = {"GET": IsProjectMember, "POST": IsProjectMember}
    filter_serializer_class = TaskFilterSerializer

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        queryset = apply_task_filters(
            visible_tasks(request.user).filter(project=project),
            self.get_filters(),
            request.user,
        )
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(TaskListSerializer(page, many=True).data)

    @rate_limit("task_create")
    def post(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        serializer = TaskCreateSerializer(
            data=request.data, context={"request": request, "project": project}
        )
        serializer.is_valid(raise_exception=True)
        task = serializer.save()
        task = visible_tasks(request.user).get(pk=task.pk)
        return Response(TaskDetailSerializer(task).data, status=status.HTTP_201_CREATED)


class MyTaskListView(FilterSerializerMixin, GenericAPIView):
    permission_classes = [IsEmailVerified]
    filter_serializer_class = MyTaskFilterSerializer

    def get(self, request: Request) -> Response:
        queryset = apply_task_filters(
            visible_tasks(request.user).filter(assignee=request.user),
            self.get_filters(),
            request.user,
        )
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(MyTaskSerializer(page, many=True).data)


class ProjectBoardView(ProjectObjectMixin, APIView):
    permission_by_method = {"GET": IsProjectMember}

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        board = get_board(project.pk)
        if board is None:
            tasks = visible_tasks(request.user).filter(project=project).order_by("-id")
            board = {value: [] for value in Status.values}
            for task in tasks:
                board[task.status].append(BoardTaskSerializer(task).data)
            set_board(project.pk, board)
        return Response(board)


class TaskDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {
        "GET": IsProjectMemberOfObject,
        "PATCH": CanEditTask,
        "DELETE": CanDeleteTask,
    }

    def get(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        return Response(TaskDetailSerializer(task).data)

    def patch(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        serializer = TaskUpdateSerializer(
            task, data=request.data, partial=True, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        task = visible_tasks(request.user).get(pk=pk)
        return Response(TaskDetailSerializer(task).data)

    def delete(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        with transaction.atomic():
            log_activity(
                task.project,
                request.user,
                Verb.TASK_DELETED,
                payload={"task_ref": task.ref, "task_title": task.title},
                notify=[task.assignee_id, task.reporter_id],
            )
            task.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaskStatusView(ScopedObjectMixin, APIView):
    permission_by_method = {"PATCH": CanEditTask}

    def patch(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        serializer = TaskStatusSerializer(
            task, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        task = visible_tasks(request.user).get(pk=pk)
        return Response(TaskDetailSerializer(task).data)


class TaskAssignView(ScopedObjectMixin, APIView):
    permission_by_method = {"PATCH": CanEditTask}

    def patch(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        serializer = TaskAssignSerializer(
            task, data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        task = visible_tasks(request.user).get(pk=pk)
        return Response(TaskDetailSerializer(task).data)


class TaskCommentsView(ScopedObjectMixin, GenericAPIView):
    permission_by_method = {
        "GET": IsProjectMemberOfObject,
        "POST": IsProjectMemberOfObject,
    }

    def get(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        page = self.paginate_queryset(visible_comments(request.user).filter(task=task))
        return self.get_paginated_response(CommentListSerializer(page, many=True).data)

    @rate_limit("comment_create")
    def post(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        serializer = CommentCreateSerializer(
            data=request.data, context={"request": request, "task": task}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class CommentDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {"PATCH": IsAuthorOfObject, "DELETE": IsAuthorOrManager}

    def patch(self, request: Request, pk: int) -> Response:
        comment = self.get_scoped_object(visible_comments(request.user), pk=pk)
        serializer = CommentUpdateSerializer(comment, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request: Request, pk: int) -> Response:
        self.get_scoped_object(visible_comments(request.user), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class TaskAttachmentsView(ScopedObjectMixin, APIView):
    parser_classes = [MultiPartParser]
    permission_by_method = {
        "GET": IsProjectMemberOfObject,
        "POST": IsProjectMemberOfObject,
    }

    def get(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        attachments = visible_attachments(request.user).filter(task=task)
        return Response(AttachmentListSerializer(attachments, many=True).data)

    @rate_limit("upload")
    def post(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        serializer = AttachmentUploadSerializer(
            data=request.data, context={"request": request, "task": task}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class AttachmentDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {"DELETE": IsAuthorOrManager}

    def delete(self, request: Request, pk: int) -> Response:
        attachment = self.get_scoped_object(visible_attachments(request.user), pk=pk)
        storage_name = attachment.file.name
        attachment.delete()
        enqueue_after_commit(delete_attachment_file, storage_name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProjectLabelsView(ProjectObjectMixin, APIView):
    permission_by_method = {"GET": IsProjectMember, "POST": IsProjectManager}

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        labels = Label.objects.filter(project=project).annotate(
            tasks_count=Count("tasks")
        )
        return Response(LabelListSerializer(labels, many=True).data)

    def post(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        serializer = LabelCreateSerializer(
            data=request.data, context={"project": project}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class LabelDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {"PATCH": IsManagerOfObject, "DELETE": IsManagerOfObject}

    def patch(self, request: Request, pk: int) -> Response:
        label = self.get_scoped_object(visible_labels(request.user), pk=pk)
        serializer = LabelUpdateSerializer(label, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request: Request, pk: int) -> Response:
        self.get_scoped_object(visible_labels(request.user), pk=pk).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
