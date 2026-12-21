from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction
from django.utils import timezone

from apps.activity.models import ActivityLog
from apps.projects.models import Project, ProjectMember, Role
from apps.projects.services import create_project
from apps.sprints.models import Sprint
from apps.sprints.services import add_tasks, close_sprint, start_sprint
from apps.tasks.models import Comment, Label, Priority, Status, Task
from apps.tasks.services import create_task
from apps.users.models import Profile, User

DEMO_PASSWORD = "Demo-pass-123"
DEMO_USERS = [
    ("owner@demo.local", "Aigerim", "Sadykova", "kk", Role.OWNER),
    ("manager@demo.local", "Dmitry", "Ivanov", "ru", Role.MANAGER),
    ("alice@demo.local", "Alice", "Brown", "en", Role.MEMBER),
    ("bolat@demo.local", "Bolat", "Nurlanov", "kk", Role.MEMBER),
]
LABELS = [("backend", "#2563EB"), ("bug", "#DC2626"), ("docs", "#16A34A")]
# (title, status, priority, assignee index, label index, days until due)
TASKS = [
    ("Design the database schema", Status.DONE, Priority.HIGH, 1, 0, -10),
    ("Write the auth endpoints", Status.DONE, Priority.HIGH, 2, 0, -6),
    ("Fix login rate limit", Status.DONE, Priority.MEDIUM, 3, 1, -5),
    ("Add the project board", Status.IN_PROGRESS, Priority.HIGH, 2, 0, 3),
    ("Describe the API in Postman", Status.REVIEW, Priority.MEDIUM, 3, 2, 2),
    ("Send weekly digest e-mails", Status.TODO, Priority.MEDIUM, 1, 0, 5),
    ("Crash when a label is deleted", Status.TODO, Priority.CRITICAL, 2, 1, 1),
    ("Write the README", Status.TODO, Priority.LOW, None, 2, 9),
]
STATUS_PATH = {
    Status.IN_PROGRESS: [Status.IN_PROGRESS],
    Status.REVIEW: [Status.IN_PROGRESS, Status.REVIEW],
    Status.DONE: [Status.IN_PROGRESS, Status.DONE],
}


class Command(BaseCommand):
    help = "Create demo users, a project, tasks, sprints and activity."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete the demo project and users first.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        # The seed must not need a broker or an SMTP server.
        settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
        settings.TASKS_AFTER_COMMIT = False
        from settings.celery import app

        app.conf.task_always_eager = True

        if options["reset"]:
            self.reset()
        elif User.objects.filter(email="owner@demo.local").exists():
            self.stdout.write("Demo data already exists. Use --reset to rebuild it.")
            return
        with transaction.atomic():
            self.seed()
        self.stdout.write(self.style.SUCCESS("Demo data is ready."))
        self.stdout.write(f"Log in with any demo e-mail, password: {DEMO_PASSWORD}")
        for email, *_rest in DEMO_USERS:
            self.stdout.write(f"  {email}")

    def reset(self) -> None:
        Project.objects.filter(key="DEMO").delete()
        User.objects.filter(email__endswith="@demo.local").delete()
        self.stdout.write("Old demo data removed.")

    def seed(self) -> None:
        users = [self.make_user(*row[:4]) for row in DEMO_USERS]
        owner, manager = users[0], users[1]
        project = create_project(
            owner,
            {"name": "Demo Project", "key": "DEMO", "description": "Sample data."},
        )
        for user, row in zip(users[1:], DEMO_USERS[1:], strict=True):
            ProjectMember.objects.create(project=project, user=user, role=row[4])
        labels = [
            Label.objects.create(project=project, name=name, color=color)
            for name, color in LABELS
        ]
        today = timezone.localdate()
        tasks = [self.make_task(project, users, labels, row, today) for row in TASKS]
        self.make_comments(tasks, users)
        self.make_sprints(project, manager, tasks, today)
        self.stdout.write(
            f"Created {len(users)} users, {len(tasks)} tasks, "
            f"{Sprint.objects.filter(project=project).count()} sprints, "
            f"{ActivityLog.objects.filter(project=project).count()} activity records."
        )

    def make_user(self, email: str, first: str, last: str, language: str) -> User:
        user = User.objects.create_user(
            email=email,
            password=DEMO_PASSWORD,
            language=language,
            is_email_verified=True,
        )
        Profile.objects.create(user=user, first_name=first, last_name=last)
        return user

    def make_task(self, project, users, labels, row, today) -> Task:
        title, status, priority, assignee, label, days = row
        reporter = users[1]
        task = create_task(
            project,
            reporter,
            {
                "title": title,
                "priority": priority,
                "assignee": users[assignee] if assignee is not None else None,
                "due_date": today + timedelta(days=days),
                "labels": [labels[label]],
            },
        )
        for step in STATUS_PATH.get(status, []):
            Task.objects.filter(pk=task.pk).update(status=step)
        task.refresh_from_db()
        return task

    def make_comments(self, tasks: list[Task], users: list[User]) -> None:
        texts = [
            "Looks good to me.",
            "I will take a look tomorrow.",
            "Done, please check.",
        ]
        for index, task in enumerate(tasks[:5]):
            Comment.objects.create(
                task=task, author=users[index % len(users)], body=texts[index % 3]
            )

    def make_sprints(self, project, manager, tasks: list[Task], today) -> None:
        finished = Sprint.objects.create(
            project=project,
            name="Sprint 1",
            goal="Foundation",
            start_date=today - timedelta(days=14),
            end_date=today - timedelta(days=1),
        )
        add_tasks(finished, tasks[:3], manager)
        start_sprint(finished, manager)
        close_sprint(finished, manager)
        current = Sprint.objects.create(
            project=project,
            name="Sprint 2",
            goal="Boards and notifications",
            start_date=today,
            end_date=today + timedelta(days=13),
        )
        add_tasks(current, tasks[3:7], manager)
        start_sprint(current, manager)
        Sprint.objects.create(
            project=project,
            name="Sprint 3",
            goal="Polish",
            start_date=today + timedelta(days=14),
            end_date=today + timedelta(days=27),
        )
