# Taskora

A Jira-like task tracker backend: projects with roles, tasks with a status workflow,
sprints, comments, attachments, an activity history and notifications.
Built with Django 5.2 and Django REST Framework.

**Highlights**

- E-mail login with JWT. Logout puts tokens into a Redis blacklist.
- E-mail confirmation with a 6-digit code (OTP) kept in Redis.
- Roles inside a project: owner, manager, member. Non-members get `404`.
- Redis: cache, rate limits, OTP, user language, distributed locks.
- Celery: deferred jobs (e-mails, export) and periodic jobs (reminders, cleanup, digest).
- Languages: English, Russian, Kazakh (`en`, `ru`, `kk`).
- Admin panel with Jazzmin.
- 127 tests (pytest) and `ruff` without warnings.

## Run it in 5 minutes

You need Python 3.12 and Redis (`brew install redis && brew services start redis`).

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Open `.env` and put a value into `SECRET_KEY` (the command to generate one is in
the file). Then:

```bash
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

The API is now at `http://127.0.0.1:8000/api/`. Check it: `GET /api/health/`.
Log in with any demo account (password `Demo-pass-123`):
`owner@demo.local`, `manager@demo.local`, `alice@demo.local`, `bolat@demo.local`.

E-mails (confirmation codes, notifications) are printed to the server console in
local mode.

### Background jobs (optional)

Run each command in its own terminal:

```bash
celery -A settings worker -l info
celery -A settings beat -l info
```

The worker executes tasks, beat is the clock that queues the periodic ones.
Without them the API still works, but e-mails and reminders wait in the queue.
`GET /api/health/` shows whether beat is alive.

### Tests and code style

```bash
pytest
ruff check .
ruff format --check .
```

Tests use `settings.env.test`: in-memory database, local-memory cache and Celery
in eager mode, so neither Redis nor a worker is needed.

## Try the API

Import `docs/Taskora.postman_collection.json` into Postman and run the folders
from top to bottom (65 requests). After *Register* copy the code from the server
console into the `otp` collection variable, then run *Verify e-mail*. The
*Notifications* folder logs in as `alice@demo.local`, so run `seed_demo` first.

## Main endpoints

All paths start with `/api/`. Lists are paginated:
`{count, page, page_size, total_pages, next, previous, results}`.
Filters and ordering are query parameters validated by a serializer.

| Area | Endpoints |
| --- | --- |
| Health | `GET health/` |
| Users | `POST users/register/`, `verify-email/`, `resend-otp/`, `login/`, `token/refresh/`, `logout/`, `change-password/`; `GET users/me/`; `PATCH users/me/update/` |
| Projects | `GET/POST projects/`; `GET/PATCH/DELETE projects/{id}/`; `members/` (list, add, change role, remove); `POST projects/{id}/export/`; `POST projects/{id}/transfer-ownership/` |
| Tasks | `GET/POST projects/{id}/tasks/`; `GET projects/{id}/board/`; `GET tasks/my/`; `GET/PATCH/DELETE tasks/{id}/`; `PATCH tasks/{id}/status/`, `assign/`; comments, attachments and labels |
| Sprints | `GET/POST projects/{id}/sprints/`; `GET projects/{id}/sprints/active/`; `GET/PATCH/DELETE sprints/{id}/`; `sprints/{id}/tasks/`; `POST sprints/{id}/start/`, `close/` |
| Activity | `GET projects/{id}/activity/`; `GET tasks/{id}/history/`; `GET notifications/`, `notifications/unread-count/`; `POST notifications/read-all/`, `notifications/{id}/read/` |

Task statuses: `todo -> in_progress -> review -> done`. Allowed moves:
`todo -> in_progress`; `in_progress -> todo / review / done`;
`review -> in_progress / done`; `done -> in_progress`.

## Project layout

```
settings/        base.py, conf.py, celery.py, urls.py, env/{local,prod,test}.py
apps/core        base model, paginator, decorators, mixins, locks, health check, seed_demo
apps/users       custom User, Profile, OTP, JWT with Redis blacklist
apps/projects    Project, ProjectMember, roles and permissions
apps/tasks       Task, Label, Comment, Attachment
apps/sprints     Sprint, SprintTask, start and close with a snapshot
apps/activity    ActivityLog, Notification
docs/            ER diagram and Postman collection
```

Every app has `models`, `serializers`, `views`, `urls`, `permissions`, `admin`,
`tasks` (Celery), `schedule` (beat) and `locale`.

Rules the code follows: one endpoint, one serializer; GET filters live in
serializers; views stay thin and logic lives in serializers, services, decorators
and mixins.

![ER diagram](docs/er-diagram.png)

## Redis keys

| Purpose | Key | TTL |
| --- | --- | --- |
| Confirmation code | `otp:code:<user>` (+ `otp:attempts:`, `otp:cooldown:`) | 10 min |
| Token blacklist | `jwt:blacklist:<jti>` | until the token expires |
| User language | `user:language:<user>` | 1 day |
| Rate limit | `rl:<scope>:<identity>` | window length |
| Role in project | `project:<id>:role:<user>` | 5 min |
| Task board / active sprint | `project:<id>:board`, `project:<id>:active-sprint` | 1 min |
| Unread notifications | `user:<id>:unread` | 5 min |
| Locks | `lock:project:<id>:tasks`, `:sprints`, `:ownership` | 15 s |

Cached values are deleted when the data changes (and once more after the
transaction commits).

## Celery tasks

| App | Deferred | Periodic |
| --- | --- | --- |
| core | `send_email_task` | `heartbeat` every minute |
| users | `send_otp_email_task` | `delete_unverified_users` daily |
| projects | `send_project_export` | `send_weekly_digest` on Mondays |
| tasks | `delete_attachment_file` | `remind_due_tasks` daily |
| sprints | `send_sprint_report` | `notify_ending_sprints` daily |
| activity | `deliver_notification_emails` | `cleanup_old_notifications` daily |

Tasks are queued after the database transaction commits, so a worker never sees
half-written data.

## Languages

The language is stored in `user.language` (`en`, `ru`, `kk`) and applied to every
authenticated request. Error messages, notifications and e-mails follow it.
Translations live in `apps/<app>/locale/`. After changing texts:

```bash
cd apps/<app> && django-admin makemessages -l ru -l kk --no-location && django-admin compilemessages
```

## Settings

| Module | Use |
| --- | --- |
| `settings.env.local` | development (default for `manage.py`) |
| `settings.env.prod` | production: HTTPS only, secure cookies, HSTS |
| `settings.env.test` | tests (used by `pytest.ini`) |

Secrets come from `.env`, which is not committed. `.env.example` lists the names.
