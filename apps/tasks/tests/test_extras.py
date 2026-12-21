import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.tasks.models import Attachment
from apps.tasks.tests.conftest import api


@pytest.mark.django_db
def test_comments_flow(member, other_member, manager, outsider, task_id):
    url = f"/api/tasks/{task_id}/comments/"
    created = api(member).post(url, {"body": "Looks good"}, format="json")
    assert created.status_code == 201
    assert api(member).post(url, {"body": "  "}, format="json").status_code == 400
    assert api(outsider).post(url, {"body": "hi"}, format="json").status_code == 404
    listing = api(other_member).get(url)
    assert listing.data["count"] == 1
    detail = f"/api/comments/{created.data['id']}/"
    assert (
        api(other_member).patch(detail, {"body": "x"}, format="json").status_code == 403
    )
    assert api(manager).patch(detail, {"body": "x"}, format="json").status_code == 403
    assert (
        api(member).patch(detail, {"body": "Edited"}, format="json").status_code == 200
    )
    assert api(other_member).delete(detail).status_code == 403
    assert api(manager).delete(detail).status_code == 204


@pytest.mark.django_db
def test_attachments_flow(member, other_member, manager, task_id):
    url = f"/api/tasks/{task_id}/attachments/"
    good = SimpleUploadedFile(
        "spec.pdf", b"%PDF-1.4 data", content_type="application/pdf"
    )
    created = api(member).post(url, {"file": good}, format="multipart")
    assert created.status_code == 201
    assert created.data["original_name"] == "spec.pdf"
    bad = SimpleUploadedFile("run.exe", b"MZ", content_type="application/octet-stream")
    assert api(member).post(url, {"file": bad}, format="multipart").status_code == 400
    big = SimpleUploadedFile("big.txt", b"x" * (5 * 1024 * 1024 + 1))
    assert api(member).post(url, {"file": big}, format="multipart").status_code == 400
    assert len(api(other_member).get(url).data) == 1
    detail = f"/api/attachments/{created.data['id']}/"
    assert api(other_member).delete(detail).status_code == 403
    assert api(manager).delete(detail).status_code == 204
    assert not Attachment.objects.exists()


@pytest.mark.django_db
def test_labels_flow(project, member, manager, task_id):
    url = f"/api/projects/{project.id}/labels/"
    assert api(member).post(url, {"name": "bug"}, format="json").status_code == 403
    created = api(manager).post(url, {"name": "Bug", "color": "#FF0000"}, format="json")
    assert created.status_code == 201
    assert api(manager).post(url, {"name": "bug"}, format="json").status_code == 400
    assert (
        api(manager).post(url, {"name": "x", "color": "red"}, format="json").status_code
        == 400
    )
    attach = api(member).patch(
        f"/api/tasks/{task_id}/", {"label_ids": [created.data["id"]]}, format="json"
    )
    assert attach.data["labels"][0]["name"] == "Bug"
    assert api(member).get(url).data[0]["tasks_count"] == 1
    detail = f"/api/labels/{created.data['id']}/"
    assert (
        api(member).patch(detail, {"name": "Defect"}, format="json").status_code == 403
    )
    assert (
        api(manager).patch(detail, {"name": "Defect"}, format="json").status_code == 200
    )
    assert api(manager).delete(detail).status_code == 204


@pytest.mark.django_db
def test_label_from_other_project_rejected(project, owner, member, task_id):
    from apps.projects.models import Project, ProjectMember
    from apps.tasks.models import Label

    other = Project.objects.create(name="Other", key="OTH", owner=owner)
    ProjectMember.objects.create(project=other, user=owner, role="owner")
    foreign = Label.objects.create(project=other, name="Foreign")
    response = api(member).patch(
        f"/api/tasks/{task_id}/", {"label_ids": [foreign.id]}, format="json"
    )
    assert response.status_code == 400
