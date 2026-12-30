"""A one-off, LOCAL clean-up of test projects. It is not part of the app: no screen, no route, no switch in the app.

Run it inside the API container, on the local development database only (it refuses any other). With no arguments it
is a DRY RUN: it prints every project and deletes nothing.

    python scripts/cleanup_test_projects.py
    python scripts/cleanup_test_projects.py --delete PRJ-2627-0001,PRJ-2627-0002           (shows the plan only)
    python scripts/cleanup_test_projects.py --delete PRJ-2627-0001,PRJ-2627-0002 --confirm (deletes)
    ... --delete-customers                                                                   (also unused customers)

Take a database backup before --confirm. Nothing is deleted without --confirm.

For each project it removes, in ONE transaction (all or nothing): the project, its record-store rows (order lines,
documents, modules, entitlements), its stored files (the bytes of the documents, the evidence and the lookup sheets are
rows of `stored_files`, not files on disk), its lookups, its checklists, steps, answers, evidence records and comments,
its assignments and its notifications. The audit log is append-only and is never changed: it only gets one new entry
per deleted project (and per deleted customer), with the number and no customer text.

The customer is kept unless --delete-customers is given AND no other project, kept or not, uses it.
"""

import argparse
import asyncio
import os
import sys
import uuid
from collections import Counter as Tally
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.db import create_database  # noqa: E402
from app.models import (  # noqa: E402
    AuditLog,
    ChecklistComment,
    ChecklistEvidence,
    ChecklistReview,
    ChecklistStep,
    Customer,
    Notification,
    Project,
    ProjectAssignment,
    ProjectChecklist,
    ProjectLookup,
    ProjectRecord,
    StoredFile,
)
from app.services.checklist import project_work_types  # noqa: E402

BACKUP_LINE = "Take a database backup before --confirm."
ACTOR = "cleanup script"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "postgres"}  # postgres is the compose service the API container uses
Say = Callable[[str], None]


@dataclass
class Plan:
    """What deleting one project removes. Only counts and numbers, never customer text."""

    project: Project
    customer_number: str
    shared_customer: bool
    counts: dict[str, int] = field(default_factory=dict)


def local_problem(url: str, environment: str) -> str | None:
    """Why this is not the local development database, or None when it is."""
    if environment != "development":
        return f"ENVIRONMENT is '{environment}'. This script runs on the development environment only."
    parsed = make_url(url)
    host = parsed.host or str(parsed.query.get("host") or "")
    if host and not host.startswith("/") and host not in LOCAL_HOSTS:
        return "The database is not the local development database. This script runs on the local database only."
    return None


def parse_numbers(text: str) -> list[str]:
    """The project numbers in a comma separated list: trimmed, upper case, each once, in the order given."""
    seen: dict[str, None] = {}
    for part in text.split(","):
        if part.strip():
            seen[part.strip().upper()] = None
    return list(seen)


async def _grouped(session: AsyncSession, column: Any, *where: Any) -> dict[Any, int]:
    rows = await session.execute(select(column, func.count()).where(*where).group_by(column))
    return {key: int(count) for key, count in rows.all()}


WORK_TYPE_LABELS = {"new": "New installation", "existing": "Reconfiguration", "mixed": "Mixed"}


async def overview(session: AsyncSession) -> list[dict[str, Any]]:
    """Every project with the counts the dry run prints (the customer as its number only)."""
    documents = await _grouped(session, ProjectRecord.project_id, ProjectRecord.store == "documents")
    checklists = await _grouped(session, ProjectChecklist.project_id)
    evidence = await _grouped(session, ChecklistEvidence.project_id)
    engineers = await _grouped(session, ProjectAssignment.project_id, ProjectAssignment.removed_at.is_(None))
    work = await project_work_types(session)
    rows = await session.execute(
        select(Project, Customer.number).join(Customer, Customer.id == Project.customer_id).order_by(Project.number)
    )
    return [
        {
            "number": p.number,
            "customer": customer,
            "status": p.status,
            "work_type": WORK_TYPE_LABELS.get(str(work.get(p.id)), "-"),
            "created": p.created_at.date().isoformat(),
            "documents": documents.get(p.id, 0),
            "checklists": checklists.get(p.id, 0),
            "evidence": evidence.get(p.id, 0),
            "engineers": engineers.get(p.id, 0),
        }
        for p, customer in rows.all()
    ]


TABLE = (
    ("number", "Project"),
    ("customer", "Customer"),
    ("status", "Status"),
    ("work_type", "Work type"),
    ("created", "Created"),
    ("documents", "Documents"),
    ("checklists", "Checklists"),
    ("evidence", "Evidence files"),
    ("engineers", "Engineers"),
)


def render_table(rows: list[dict[str, Any]]) -> str:
    cells = [[label for _, label in TABLE]] + [[str(row[key]) for key, _ in TABLE] for row in rows]
    widths = [max(len(line[i]) for line in cells) for i in range(len(TABLE))]
    lines = ["  ".join(text.ljust(widths[i]) for i, text in enumerate(line)).rstrip() for line in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


async def make_plan(session: AsyncSession, numbers: list[str]) -> tuple[list[Plan], list[str]]:
    """The plan for the numbers given, and the numbers that do not exist."""
    found = {p.number: p for p in (await session.scalars(select(Project).where(Project.number.in_(numbers)))).all()}
    unknown = [n for n in numbers if n not in found]
    chosen = [found[n].id for n in numbers if n in found]
    plans: list[Plan] = []
    for number in numbers:
        project = found.get(number)
        if project is None:
            continue
        customer = await session.get(Customer, project.customer_id)
        assert customer is not None
        others = await session.scalar(
            select(func.count())
            .select_from(Project)
            .where(Project.customer_id == project.customer_id, Project.id.not_in(chosen))
        )
        plan = Plan(project, customer.number, bool(others))
        plan.counts = await _counts(session, project.id)
        plans.append(plan)
    return plans, unknown


async def _count(session: AsyncSession, model: Any, *where: Any) -> int:
    return int(await session.scalar(select(func.count()).select_from(model).where(*where)) or 0)


async def _counts(session: AsyncSession, project_id: uuid.UUID) -> dict[str, int]:
    stores = await _grouped(session, ProjectRecord.store, ProjectRecord.project_id == project_id)
    steps = ChecklistStep.project_id == project_id
    return {
        "order lines": stores.get("lines", 0),
        "documents": stores.get("documents", 0),
        "modules": stores.get("modules", 0),
        "entitlements": stores.get("entitlements", 0),
        "stored files (documents, evidence, lookup sheets)": await _count(
            session, StoredFile, StoredFile.project_id == project_id
        ),
        "lookup sheets": await _count(session, ProjectLookup, ProjectLookup.project_id == project_id),
        "checklists": await _count(session, ProjectChecklist, ProjectChecklist.project_id == project_id),
        "checklist steps": await _count(session, ChecklistStep, steps),
        "steps with saved answers": await _count(session, ChecklistStep, steps, ChecklistStep.answers != {}),
        "evidence records": await _count(session, ChecklistEvidence, ChecklistEvidence.project_id == project_id),
        "step comments": await _count(session, ChecklistComment, ChecklistComment.project_id == project_id),
        "step reviews": await _count(session, ChecklistReview, ChecklistReview.project_id == project_id),
        "assignments": await _count(session, ProjectAssignment, ProjectAssignment.project_id == project_id),
        "notifications": await _count(session, Notification, Notification.project_id == project_id),
    }


def describe(plan: Plan, delete_customers: bool) -> list[str]:
    lines = [f"{plan.project.number}  (customer {plan.customer_number}, status {plan.project.status})"]
    lines += [f"    {count:>5}  {name}" for name, count in plan.counts.items()]
    if not delete_customers:
        lines.append(f"    customer {plan.customer_number} is kept")
    elif plan.shared_customer:
        lines.append(f"    customer {plan.customer_number} is kept: another project uses it")
    else:
        lines.append(f"    customer {plan.customer_number} is removed too if no other project uses it")
    return lines


async def write_audit(session: AsyncSession, *, action: str, subject_type: str, number: str, **details: Any) -> None:
    """One entry in the append-only audit log: who (the script), what, the number and the time (set by the database).
    No customer text."""
    session.add(
        AuditLog(
            actor_id=None,
            actor_label=ACTOR,
            action=action,
            subject_type=subject_type,
            subject_id=number,
            subject_label=number,
            details={"number": number, **details},
        )
    )
    await session.flush()


async def remove(session: AsyncSession, plan: Plan) -> None:
    """Deletes one project and everything of it, children first. The caller owns the transaction."""
    pid = plan.project.id
    for model in (
        Notification,
        ProjectLookup,
        ChecklistEvidence,
        ChecklistComment,
        ChecklistStep,
        ProjectChecklist,
        ProjectAssignment,
        ProjectRecord,
        StoredFile,
    ):
        await session.execute(delete(model).where(model.project_id == pid))
    await session.execute(delete(Project).where(Project.id == pid))
    await write_audit(session, action="project_deleted_by_cleanup", subject_type="project", number=plan.project.number)


async def remove_unused_customers(session: AsyncSession, plans: list[Plan]) -> list[str]:
    """Deletes a customer only when no project, kept or deleted just now, uses it any more."""
    gone: list[str] = []
    for customer_id in dict.fromkeys(p.project.customer_id for p in plans):
        customer = await session.get(Customer, customer_id)
        if customer is None or await _count(session, Project, Project.customer_id == customer_id):
            continue
        number = customer.number
        await session.delete(customer)  # its sites go with it
        await session.flush()
        await write_audit(session, action="customer_deleted_by_cleanup", subject_type="customer", number=number)
        gone.append(number)
    return gone


async def run(
    url: str,
    environment: str,
    *,
    delete_numbers: str | None = None,
    confirm: bool = False,
    delete_customers: bool = False,
    say: Say = print,
) -> int:
    """The whole script; returns the exit code. Nothing is deleted unless `confirm` is set."""
    say(BACKUP_LINE)
    problem = local_problem(url, environment)
    if problem:
        say(f"Refused. {problem}")
        return 2
    wants_delete = delete_numbers is not None
    if (confirm or delete_customers) and not wants_delete:
        say("Refused. --confirm and --delete-customers go with --delete PRJ-...,PRJ-...")
        return 2
    numbers = parse_numbers(delete_numbers or "")
    if wants_delete and not numbers:
        say("Refused. --delete needs at least one project number, for example --delete PRJ-2627-0001,PRJ-2627-0002")
        return 2

    db = create_database(url)
    try:
        async with db.sessions() as session:
            if not wants_delete:
                rows = await overview(session)
                say(render_table(rows) if rows else "There are no projects.")
                say(f"{len(rows)} project(s). Dry run: nothing was deleted.")
                return 0
            plans, unknown = await make_plan(session, numbers)
            if unknown:
                say(f"Refused. These project numbers do not exist: {', '.join(unknown)}. Nothing was deleted.")
                return 2
            say("This will remove:")
            for plan in plans:
                for line in describe(plan, delete_customers):
                    say(line)
            say("The audit log is not changed; one entry is added per deleted project.")
            if not confirm:
                say("Nothing was deleted. Add --confirm to delete.")
                return 0
            await session.rollback()  # the plan was only a read; the work below is one transaction of its own

        async with db.sessions() as session, session.begin():
            fresh, missing = await make_plan(session, numbers)
            if missing:
                say(f"Refused. These project numbers do not exist: {', '.join(missing)}. Nothing was deleted.")
                return 2
            removed = Tally[str]()
            for plan in fresh:
                await remove(session, plan)
                removed.update(plan.counts)
            customers = await remove_unused_customers(session, fresh) if delete_customers else []

        async with db.sessions() as session:
            left = [row["number"] for row in await overview(session)]
        say("Done. Removed in one transaction:")
        say(f"    projects: {', '.join(p.project.number for p in fresh)}")
        for name, count in removed.items():
            say(f"    {count:>5}  {name}")
        say(f"    customers removed: {', '.join(customers) if customers else 'none'}")
        say(f"Remaining projects ({len(left)}): {', '.join(left) if left else 'none'}")
        return 0
    finally:
        await db.engine.dispose()


def load_env(path: Path) -> None:
    """Reads KEY=VALUE lines from a local .env into the environment, without overriding what is already set."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dry run by default; deletes only with --delete ... --confirm.")
    parser.add_argument(
        "--delete", metavar="PRJ-...,PRJ-...", help="the project numbers to delete, separated by commas"
    )
    parser.add_argument("--confirm", action="store_true", help="really delete (without it, only the plan is shown)")
    parser.add_argument("--delete-customers", action="store_true", help="also delete customers no other project uses")
    args = parser.parse_args(argv)
    load_env(BACKEND / ".env")
    settings = get_settings()
    url = os.environ.get("DATABASE_URL") or settings.database_url
    return asyncio.run(
        run(
            url,
            os.environ.get("ENVIRONMENT") or settings.environment,
            delete_numbers=args.delete,
            confirm=args.confirm,
            delete_customers=args.delete_customers,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
