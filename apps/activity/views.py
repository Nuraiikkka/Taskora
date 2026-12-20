from rest_framework import status
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.activity.cache import forget_unread, get_unread_count
from apps.activity.models import ActivityLog, Notification
from apps.activity.permissions import IsNotificationRecipient
from apps.activity.serializers import (
    ActivityFilterSerializer,
    ActivityListSerializer,
    MarkAllReadSerializer,
    NotificationFilterSerializer,
    NotificationListSerializer,
    NotificationReadSerializer,
    TaskHistorySerializer,
    UnreadCountSerializer,
)
from apps.core.mixins import FilterSerializerMixin
from apps.projects.mixins import ProjectObjectMixin
from apps.projects.permissions import IsProjectMember
from apps.tasks.mixins import ScopedObjectMixin
from apps.tasks.permissions import IsProjectMemberOfObject
from apps.tasks.services import visible_tasks
from apps.users.permissions import IsEmailVerified


class ProjectActivityView(FilterSerializerMixin, ProjectObjectMixin, GenericAPIView):
    permission_by_method = {"GET": IsProjectMember}
    filter_serializer_class = ActivityFilterSerializer

    def get(self, request: Request, project_id: int) -> Response:
        project = self.get_project(project_id)
        queryset = ActivityLog.objects.filter(project=project).select_related(
            "actor__profile"
        )
        params = self.get_filters()
        if "verb" in params:
            queryset = queryset.filter(verb=params["verb"])
        if "actor" in params:
            queryset = queryset.filter(actor_id=params["actor"])
        if "task" in params:
            queryset = queryset.filter(task_id=params["task"])
        if "date_from" in params:
            queryset = queryset.filter(created_at__date__gte=params["date_from"])
        if "date_to" in params:
            queryset = queryset.filter(created_at__date__lte=params["date_to"])
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(ActivityListSerializer(page, many=True).data)


class TaskHistoryView(ScopedObjectMixin, GenericAPIView):
    permission_by_method = {"GET": IsProjectMemberOfObject}

    def get(self, request: Request, pk: int) -> Response:
        task = self.get_scoped_object(visible_tasks(request.user), pk=pk)
        queryset = ActivityLog.objects.filter(task=task).select_related(
            "actor__profile"
        )
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(TaskHistorySerializer(page, many=True).data)


def user_notifications(request: Request):
    return Notification.objects.filter(recipient=request.user).select_related(
        "activity__actor__profile"
    )


class NotificationListView(FilterSerializerMixin, GenericAPIView):
    permission_classes = [IsEmailVerified]
    filter_serializer_class = NotificationFilterSerializer

    def get(self, request: Request) -> Response:
        queryset = user_notifications(request)
        if "is_read" in (params := self.get_filters()):
            queryset = queryset.filter(is_read=params["is_read"])
        page = self.paginate_queryset(queryset)
        return self.get_paginated_response(
            NotificationListSerializer(page, many=True).data
        )


class UnreadCountView(APIView):
    permission_classes = [IsEmailVerified]

    def get(self, request: Request) -> Response:
        count = get_unread_count(request.user.id)
        return Response(UnreadCountSerializer({"count": count}).data)


class MarkAllReadView(APIView):
    permission_classes = [IsEmailVerified]

    def post(self, request: Request) -> Response:
        serializer = MarkAllReadSerializer(data={}, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class NotificationReadView(ScopedObjectMixin, APIView):
    permission_by_method = {"POST": IsNotificationRecipient}

    def post(self, request: Request, pk: int) -> Response:
        notification = self.get_scoped_object(user_notifications(request), pk=pk)
        serializer = NotificationReadSerializer(notification, data={})
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class NotificationDetailView(ScopedObjectMixin, APIView):
    permission_by_method = {"DELETE": IsNotificationRecipient}

    def delete(self, request: Request, pk: int) -> Response:
        notification = self.get_scoped_object(user_notifications(request), pk=pk)
        notification.delete()
        forget_unread([request.user.id])
        return Response(status=status.HTTP_204_NO_CONTENT)
