from django.urls import path

from apps.projects import views

app_name = "projects"

urlpatterns = [
    path("", views.ProjectListCreateView.as_view(), name="list-create"),
    path("<int:pk>/", views.ProjectDetailView.as_view(), name="detail"),
    path("<int:pk>/members/", views.MemberListCreateView.as_view(), name="members"),
    path(
        "<int:pk>/members/<int:member_id>/",
        views.MemberDetailView.as_view(),
        name="member-detail",
    ),
    path("<int:pk>/export/", views.ProjectExportView.as_view(), name="export"),
    path(
        "<int:pk>/transfer-ownership/",
        views.TransferOwnershipView.as_view(),
        name="transfer-ownership",
    ),
]
