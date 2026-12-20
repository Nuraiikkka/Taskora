from django.urls import path

from apps.activity import views

app_name = "activity"

urlpatterns = [
    path(
        "projects/<int:project_id>/activity/",
        views.ProjectActivityView.as_view(),
        name="project-activity",
    ),
    path(
        "tasks/<int:pk>/history/", views.TaskHistoryView.as_view(), name="task-history"
    ),
    path("notifications/", views.NotificationListView.as_view(), name="notifications"),
    path(
        "notifications/unread-count/",
        views.UnreadCountView.as_view(),
        name="unread-count",
    ),
    path("notifications/read-all/", views.MarkAllReadView.as_view(), name="read-all"),
    path(
        "notifications/<int:pk>/read/",
        views.NotificationReadView.as_view(),
        name="read",
    ),
    path(
        "notifications/<int:pk>/",
        views.NotificationDetailView.as_view(),
        name="notification",
    ),
]
