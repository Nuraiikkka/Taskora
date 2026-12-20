from django.urls import path

from apps.tasks import views

app_name = "tasks"

urlpatterns = [
    path(
        "projects/<int:project_id>/tasks/",
        views.ProjectTaskListCreateView.as_view(),
        name="project-tasks",
    ),
    path(
        "projects/<int:project_id>/board/",
        views.ProjectBoardView.as_view(),
        name="project-board",
    ),
    path(
        "projects/<int:project_id>/labels/",
        views.ProjectLabelsView.as_view(),
        name="project-labels",
    ),
    path("tasks/my/", views.MyTaskListView.as_view(), name="my-tasks"),
    path("tasks/<int:pk>/", views.TaskDetailView.as_view(), name="task-detail"),
    path("tasks/<int:pk>/status/", views.TaskStatusView.as_view(), name="task-status"),
    path("tasks/<int:pk>/assign/", views.TaskAssignView.as_view(), name="task-assign"),
    path(
        "tasks/<int:pk>/comments/",
        views.TaskCommentsView.as_view(),
        name="task-comments",
    ),
    path(
        "tasks/<int:pk>/attachments/",
        views.TaskAttachmentsView.as_view(),
        name="task-attachments",
    ),
    path("comments/<int:pk>/", views.CommentDetailView.as_view(), name="comment"),
    path(
        "attachments/<int:pk>/",
        views.AttachmentDetailView.as_view(),
        name="attachment",
    ),
    path("labels/<int:pk>/", views.LabelDetailView.as_view(), name="label"),
]
