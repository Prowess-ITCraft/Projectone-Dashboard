# Project One API

The backend for Project One. It will replace the frontend's local data adapter without any screen changing. Stages B0 (foundations) and B1 (roles, permissions, audit, identifiers, development tools) are built; feature endpoints arrive with the frontend stages they serve.

## Stack

Python 3.12, FastAPI, Pydantic v2, PostgreSQL 16, SQLAlchemy 2 (async) with asyncpg, Alembic. Tests use pytest against a real PostgreSQL. Decisions are in `docs/adr/`.

## Run it

With Docker (from the repository root):

```sh
docker compose up api
```

The API listens on http://localhost:9666 and PostgreSQL is published on 9667 for local tools. Migrations run on start.

Without Docker:

```sh
cd backend
python -m venv .venv
.venv/Scripts/pip install -r requirements-dev.txt     # .venv/bin/pip on Linux and macOS
.venv/Scripts/python scripts/local_postgres.py        # prints a DATABASE_URL and keeps PostgreSQL running
# in a second terminal, with DATABASE_URL and ENVIRONMENT=development set:
.venv/Scripts/alembic upgrade head
.venv/Scripts/uvicorn app.main:build --factory --port 9666 --no-access-log
```

`--no-access-log` matters: the server's own access log prints full URLs, and query strings can hold customer data. The application writes its own request line (method, path, status, time, request id) without them.

Create the development accounts once the migrations have run (both passwords must meet the password rules: 10 characters or more with an uppercase letter, a lowercase letter, a number and a special character; keep them in the environment or a local `.env`, never in the repository):

```sh
ADMIN_EMAIL=you@example.com ADMIN_PASSWORD=... DEFAULT_ENGINEER_PASSWORD=... .venv/Scripts/python scripts/seed_accounts.py
```

It creates the Admin, Engineer 01 and Engineer 02 (engineer01@ and so on, at the Admin's domain unless `ENGINEER_EMAIL_DOMAIN` is set) and prints nothing secret. Every account chooses a new password at first sign-in; these starting passwords do not expire. Running it again creates only what is missing and never changes an existing password. With any other `ENVIRONMENT` it refuses to run.

An Admin is created, or given a new password, only with a command on the server, in every environment. It prints a temporary password once:

```sh
.venv/Scripts/python scripts/admin_account.py create --email name@example.com --name "Full Name"
.venv/Scripts/python scripts/admin_account.py reset --email name@example.com
```

Engineers are added, edited and reset by an Admin on the Users page. Each new or reset account gets its own random password, shown once and valid for 48 hours (ADR 0013).

In development you can also create two invented accounts without passwords with `POST /dev/seed` and act as one with the header `X-Dev-User: asha` (Admin) or `X-Dev-User: ravi` (Engineer). Interactive docs are at `/docs` in development only.

## Check it

```sh
.venv/Scripts/ruff check .
.venv/Scripts/ruff format --check .
.venv/Scripts/mypy app tests
.venv/Scripts/pytest
```

Tests need no Docker: without `TEST_DATABASE_URL` they start an embedded PostgreSQL. CI sets `TEST_DATABASE_URL` to a PostgreSQL service.

## Endpoints so far

| Method and path       | Who                    | What                                                                    |
| --------------------- | ---------------------- | ----------------------------------------------------------------------- |
| `GET /health`         | anyone                 | Process is up                                                           |
| `GET /health/ready`   | anyone                 | Database answers                                                        |
| `GET /version`        | anyone                 | Version and environment                                                 |
| `POST /auth/login`    | anyone                 | Sign in; sets the session cookie and the remembered browser cookie     |
| `POST /auth/logout`   | anyone                 | Ends the session                                                        |
| `POST /auth/change-password` | signed in       | Replaces the password; the new one must meet the password rules |
| `GET /me`             | signed in              | The user, role, permitted actions and whether a new password is due     |
| `GET, POST /users`, `PATCH /users/{id}`, `POST /users/{id}/reset-password`, `/deactivate`, `/activate` | Admin | Accounts; editing and resetting are for engineers only |
| `GET /assignments`, `GET, PUT /projects/{id}/assignments`, `DELETE /projects/{id}/assignments/{engineer}` | Admin; engineers read those of their projects (names only on a past project) | Engineers on projects |
| `GET /my/projects` | signed in | Every project the engineer is or was on, with its status and `relation` (active or past, view only; ADR 0010) |
| `GET /notifications`, `POST /notifications/{id}/read`, `/read-all` | signed in | The user's alerts |
| `GET /projects/{id}/checklist` | Admin or assigned engineer | The steps of every checklist the caller may see (an engineer: published only), each with its checklist, module and status |
| `PUT .../checklist/steps/{id}/answers` | assigned engineer | Save the answers to a step's questions (yes/no, number, text, checkbox); the server checks them, works out the path again, and refuses hidden, blocked, locked and complete steps (ADR 0011) |
| `PUT .../checklist/steps/{id}/server-name` | assigned engineer | Save the server name on a step that asks for one, until it is completed |
| `POST .../checklist/steps/{id}/skip` | assigned engineer | Skip an optional, not started step with a reason (10+ characters); it counts as done |
| `POST .../checklist/steps/{id}/approve` | Admin | Approve a step that waits for review. The body names the `attempt` on screen; work decided on or done again since is refused (409 `review_changed`) (ADR 0014) |
| `POST .../checklist/steps/{id}/reject`, `/undo-approval` | Admin | Send a waiting step back, or undo an approval; both need a reason |
| `POST .../checklists/{id}/approve-all` | Admin | Approve the listed waiting steps of one checklist, all or none |
| `GET /reviews/waiting` | Admin | The checklists with steps waiting for review, on projects in progress, longest waiting first |
| `GET .../checklist/evidence/{id}/view` | Admin, or an engineer who is or was on the project (engineers: published checklists only) | Open evidence in the page (images, PDF) |
| `GET .../checklist/evidence/{id}/content` | Admin | Download evidence (the only way to get a file stored as HEIC before uploads were converted to JPG) |
| `POST /projects/{id}/lookups/domain/preview` | Admin (`manage_lookup`) | Read the filled lookup sheet (.xlsx or .csv); saves nothing |
| `POST /projects/{id}/lookups/domain` | Admin, project in progress | Save the sheet as the next version and alert the assigned engineers |
| `GET /projects/{id}/lookups/domain` | Admin, or an engineer who is or was on the project | The current table and its views, or none |
| `GET /projects/{id}/checklists/draft-options` | Admin | What to ask before generating: new or existing as the module's PI lines suggest it (ADR 0012), and Hyper-V (ADR 0009) |
| `GET /work-types` | Admin | New, existing or mixed for every project (ADR 0012) |
| `GET, POST /projects/{id}/checklists` | Admin or assigned engineer; POST Admin | The project's checklists; POST drafts one for a module from the published SOP |
| `POST .../checklists/{id}/publish`, `DELETE .../checklists/{id}`, `POST .../checklists/{id}/steps`, `PUT .../checklists/{id}/order` | Admin | Publish a draft (alerts the assigned engineers), discard a draft, add a step, reorder (ADR 0008) |
| `/store/...`          | signed in, by permission and assignment | The record store the frontend data layer saves through |
| `GET /roles`          | signed in              | Roles and their actions (permissions are data)                          |
| `POST /dev/seed`      | development only       | Creates the Admin and Engineer development accounts                     |
| `POST /dev/reset`     | development only, Admin | Clears counters, settings and users, reseeds; the audit log is kept    |
| `POST /store/reset`   | development only, Admin | Deletes every customer, project and shared record; accounts and the audit log are kept |
| `GET /openapi.json`   | development only       | The contract                                                            |

Errors always have the shape `{ code, message, reason?, request_id }`.

## Layout

```text
app/
  main.py        application factory, request id and log line, error shape
  config.py      settings from the environment
  db.py          engine and one transaction per request
  api/           thin routers (health, identity, dev tools) and request dependencies
  services/      rules with database access: audit writer, permissions, counters, settings, seed
  domain/        pure rules: role matrix, financial year and readable numbers
  models/        SQLAlchemy models
  schemas/       response models
migrations/      Alembic (0001 baseline, 0002 identity, audit and counters, 0003 accounts, projects and assignments, 0004 to 0006 default password, engineer checklist, SOP sets, 0007 checklists per module, 0015 temporary password expiry, 0016 remembered browsers, 0017 evidence review)
scripts/         local PostgreSQL without Docker, the development accounts and the Admin command
tests/           pytest, one database copy per test
```

Rules for contributors are in `docs/RULES.md`; short facts in `docs/MEMORY.md`; what is next in `docs/TASKS.md`.

## Lookup sheet

The customer's filled "domain" sheet is uploaded per project and never creates or changes a checklist step. A step shows a view of it when the step of the same title in the newest published version of its SOP set has `params.lookup`; this is read each time the checklist is read. Run `scripts/seed_sop.py` after `alembic upgrade head` to add version 2 of the server set, which carries those params. The script adds a version only when the file's version is higher than the newest stored one.

## Step settings

The server name box, the separate evidence fields (`slot` on an evidence upload), sub-points, Skip and the lookup views come from the params of the step with the same title in the newest published version of the SOP set, read each time (`app/domain/step_settings.py` lists the keys). The server reconfiguration set (`sop_server_reconfiguration.json`, ADR 0011) is built from the server set by reference and adds questions (`fields`) and path params (`step_key`, `path_group`). Versions 3 to 5 of the server set carry them; a step also answers to the old titles in `title_aliases` (version 5), so renaming a step does not cut off checklists copied under the old title; version 4 also marks the steps that depend on a choice made when generating (`when`, ADR 0009). What engineers enter is stored on the checklist step and evidence rows. A step with separate evidence fields takes up to `EVIDENCE_MAX_FILES` (5) files in each field; any other step that many in all. A skipped step has the state `complete` plus who, when and why.

