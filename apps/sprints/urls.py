from django.urls import path

from apps.sprints import views

app_name = "sprints"

urlpatterns = [
    path(
        "projects/<int:project_id>/sprints/",
        views.ProjectSprintListCreateView.as_view(),
        name="project-sprints",
    ),
    path(
        "projects/<int:project_id>/sprints/active/",
        views.ActiveSprintView.as_view(),
        name="active",
    ),
    path("sprints/<int:pk>/", views.SprintDetailView.as_view(), name="detail"),
    path("sprints/<int:pk>/tasks/", views.SprintTasksView.as_view(), name="tasks"),
    path(
        "sprints/<int:pk>/tasks/<int:task_id>/",
        views.SprintTaskDetailView.as_view(),
        name="task-detail",
    ),
    path("sprints/<int:pk>/start/", views.SprintStartView.as_view(), name="start"),
    path("sprints/<int:pk>/close/", views.SprintCloseView.as_view(), name="close"),
]
