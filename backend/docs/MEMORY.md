# Memory

Short facts a new contributor needs before changing the backend. Rules are in `RULES.md`; decisions with reasons in `adr/`.

- The frontend talks to data only through its `ProjectOneApi` interface (`frontend/src/data/api.jsx`), served today by a local IndexedDB adapter. The backend replaces that adapter stage by stage, one stage behind the frontend interface. Backend stages B0 to B10 map to frontend stages 0 to 12.
- Ports: API 9666, frontend 9555, PostgreSQL published on 9667 by Docker Compose.
- Environments: `development`, `staging`, `production`. Development alone has the dev tools, `/docs` and the `X-Dev-User` header.
- Roles are Admin and Engineer, stored as rows; the matrix mirrors the frontend. Owner decisions, 17 and 20 Nov 2026: an engineer sees only assigned projects and changes checklist progress and nothing else (complete a step, upload evidence, comment); order lines are read only to them. Only an Admin manages users, assignments, documents, lines and the checklist's structure (ADR 0006).
- Sign-in is an httpOnly session cookie (ADR 0005). Changes made with it need the `X-Requested-With: ProjectOne` header. The `X-Dev-User` header still works in development only (a bare name means name@dev.local).
- Admins are created and reset only by `scripts/admin_account.py` (ADR 0013); an Admin adds engineers on the Users page. Every new or reset account gets a random temporary password, shown once and valid for 48 hours. `scripts/seed_accounts.py` is for development only: an Admin and two engineers, who start on `DEFAULT_ENGINEER_PASSWORD`.
- A browser that has signed in before has its own limit on wrong passwords (`remembered_browsers`). Anything that replaces a password or deactivates an account must call `end_all_sessions` and `forget_browsers`.
- The audit log is append-only by database trigger. The development reset keeps it and records itself in it.
- Tests run on a real PostgreSQL: `TEST_DATABASE_URL` in CI, an embedded server (pgserver) locally. Migrations run once into a template; each test gets its own copy.
- A finished step waits for an Admin's review (ADR 0014, `services/review.py`). Evidence counts only for the step's current `attempt`; older files are history. Never delete them, and never reset a finished step.
- No object store yet: uploaded files are kept in `stored_files` in PostgreSQL until it arrives.

## Current state (after B0, B1 and accounts)

- Endpoints: health, version, sign-in, `/me`, `/roles`, users, assignments, notifications, the project checklist (`/projects/{id}/checklist`), the engineer's view (`/my/projects`, `/projects/{id}/work`), the record store (`/store`, Admin only), dev seed, reset and sample steps, the OpenAPI document.
- Tables: roles, role_actions, users, sessions, login_attempts, audit_log, settings, counters, customers, sites, projects, project_records, stored_files, app_records, project_assignments, notifications, checklist_steps, checklist_evidence, checklist_comments.
- The frontend's data layer saves through `/store`; its intake rules still run in the browser (ADR 0005 consequences).
- 70 tests, including sign-in, sessions, rate limiting, assignment visibility (404 for unassigned projects), notifications, deactivation and the seed script.
