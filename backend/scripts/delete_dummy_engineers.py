"""A one-off, LOCAL removal of dummy engineer accounts. It is not part of the app: no screen, no route.

With no --apply it is a DRY RUN: it prints what would be removed or changed and changes nothing.

    python scripts/delete_dummy_engineers.py --email engineer03@test.com --email engineer04@test.com
    ... --apply                          (asks you to type DELETE, then deletes)
    ... --apply --include-project-work   (also removes their evidence, comments and completions)

The accounts are only the ones named with --email. Admins are never deleted. Back the database up first; see
docs/delete-dummy-engineers.md. It refuses anything but the local development database.

Everything happens in ONE transaction. A step the account completed or skipped is reopened, as the Admin's "reset step"
does, except that other people's evidence stays. A completed step that loses evidence it needs is reopened too. A step
the account added is deleted, or kept as an ordinary step when someone else has worked on it. The audit log is
append-only and is never changed: its old entries stay, and one entry per deleted account is added.
"""

import argparse
import asyncio
import os
import sys
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

SCRIPTS = Path(__file__).resolve().parent
BACKEND = SCRIPTS.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(SCRIPTS))

from cleanup_test_projects import load_env, local_problem  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import create_database  # noqa: E402
from app.domain.role_matrix import ADMIN_ROLE, ENGINEER_ROLE  # noqa: E402
from app.models import (  # noqa: E402
    AuditLog,
    ChecklistComment,
    ChecklistEvidence,
    ChecklistReview,
    ChecklistStep,
    LoginAttempt,
    Notification,
    ProjectAssignment,
    ProjectChecklist,
    ProjectLookup,
    RememberedBrowser,
    SopVersion,
    StoredFile,
    User,
    UserSession,
)
from app.services.auth import normalise_email  # noqa: E402
from app.services.checklist import (  # noqa: E402
    AWAITING,
    COMPLETE,
    PENDING,
    _renumber,
    checklist_steps,
    recalculate,
)

ACTOR = "delete engineers script"
WORD = "DELETE"
Say = Callable[[str], None]
Ask = Callable[[str], str]

# Every foreign key that points at users, and what this script does with it. A test compares this with the database,
# so a new one cannot be forgotten.
USER_REFERENCES: dict[tuple[str, str], str] = {
    ("sessions", "user_id"): "deleted",
    ("remembered_browsers", "user_id"): "deleted",
    ("notifications", "user_id"): "deleted",
    ("project_assignments", "engineer_id"): "deleted",
    ("project_assignments", "assigned_by"): "refused if on another account's assignment",
    ("project_assignments", "removed_by"): "emptied",
    ("project_assignments", "handed_over_to"): "re-pointed to the Admin who reassigned",
    ("project_lookups", "uploaded_by"): "refused",
    ("sop_versions", "published_by"): "emptied",
    ("project_checklists", "created_by"): "emptied",
    ("project_checklists", "published_by"): "emptied",
    ("checklist_steps", "completed_by"): "project work: step reopened",
    ("checklist_steps", "skipped_by"): "project work: step reopened",
    ("checklist_steps", "added_by"): "project work: step deleted, or kept as an ordinary step",
    ("checklist_evidence", "uploaded_by"): "project work: file deleted",
    ("checklist_comments", "author_id"): "project work: comment deleted",
    ("checklist_reviews", "submitted_by"): "emptied",
    ("checklist_reviews", "decided_by"): "refused",
}

PROJECT_WORK = (
    "evidence files",
    "step comments",
    "steps completed",
    "steps skipped",
    "steps added",
)


class Refused(Exception):
    """Why nothing may be deleted."""


@dataclass
class Account:
    user: User
    counts: dict[str, int] = field(default_factory=dict)


@dataclass
class Plan:
    accounts: list[Account]
    # the steps with any work of these accounts: (step id, checklist id, project id)
    steps: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]
    blockers: list[str]

    @property
    def ids(self) -> list[uuid.UUID]:
        return [a.user.id for a in self.accounts]

    @property
    def projects(self) -> int:
        return len({project for _, _, project in self.steps})


async def _count(session: AsyncSession, model: Any, *where: Any) -> int:
    return int(await session.scalar(select(func.count()).select_from(model).where(*where)) or 0)


async def _counts(session: AsyncSession, user: User) -> dict[str, int]:
    uid = user.id
    a, c, s = ProjectAssignment, ProjectChecklist, ChecklistStep
    return {
        "sign-in sessions": await _count(session, UserSession, UserSession.user_id == uid),
        "remembered browsers": await _count(session, RememberedBrowser, RememberedBrowser.user_id == uid),
        "sign-in attempts": await _count(session, LoginAttempt, LoginAttempt.email == user.email),
        "notifications": await _count(session, Notification, Notification.user_id == uid),
        "project assignments (current and past)": await _count(session, a, a.engineer_id == uid),
        "other accounts' handovers to re-point": await _count(
            session, a, a.handed_over_to == uid, a.engineer_id != uid
        ),
        "removals by this account to empty": await _count(session, a, a.removed_by == uid, a.engineer_id != uid),
        "checklist 'created/published by' to empty": await _count(
            session, c, or_(c.created_by == uid, c.published_by == uid)
        ),
        "SOP 'published by' to empty": await _count(session, SopVersion, SopVersion.published_by == uid),
        "evidence files": await _count(session, ChecklistEvidence, ChecklistEvidence.uploaded_by == uid),
        "step comments": await _count(session, ChecklistComment, ChecklistComment.author_id == uid),
        "steps completed": await _count(session, s, s.completed_by == uid),
        "steps skipped": await _count(session, s, s.skipped_by == uid),
        "steps added": await _count(session, s, s.added_by == uid),
        "audit log entries (kept, never changed)": await _count(session, AuditLog, AuditLog.actor_id == uid),
    }


async def make_plan(session: AsyncSession, emails: Sequence[str], *, lock: bool = False) -> Plan:
    """What deleting the named accounts would touch. Raises Refused for accounts that may not be deleted."""
    query = select(User).where(User.email.in_(emails))
    if lock:
        query = query.with_for_update()  # nothing new can point at these accounts until the transaction ends
    found = {u.email: u for u in (await session.scalars(query)).all()}
    unknown = [e for e in emails if e not in found]
    if unknown:
        raise Refused(f"No account has this email: {', '.join(unknown)}.")
    admins = [e for e in emails if found[e].role == ADMIN_ROLE]
    if admins:
        raise Refused(f"An Admin is never deleted: {', '.join(admins)}.")
    others = [e for e in emails if found[e].role != ENGINEER_ROLE]
    if others:
        raise Refused(f"Only engineer accounts can be deleted: {', '.join(others)}.")
    ids = [found[e].id for e in emails]
    if not await _count(session, User, User.role == ADMIN_ROLE, User.is_active.is_(True), User.id.not_in(ids)):
        raise Refused("There would be no active Admin left.")

    accounts = [Account(found[e], await _counts(session, found[e])) for e in emails]

    s = ChecklistStep
    with_evidence = select(ChecklistEvidence.step_id).where(ChecklistEvidence.uploaded_by.in_(ids))
    with_comment = select(ChecklistComment.step_id).where(ChecklistComment.author_id.in_(ids))
    rows = await session.execute(
        select(s.id, s.checklist_id, s.project_id).where(
            or_(
                s.completed_by.in_(ids),
                s.skipped_by.in_(ids),
                s.added_by.in_(ids),
                s.id.in_(with_evidence),
                s.id.in_(with_comment),
            )
        )
    )
    steps = [(step, checklist, project) for step, checklist, project in rows.all()]

    blockers: list[str] = []
    a = ProjectAssignment
    if await _count(session, a, a.assigned_by.in_(ids), a.engineer_id.not_in(ids)):
        blockers.append("An account here assigned another engineer to a project.")
    if await _count(session, ProjectLookup, ProjectLookup.uploaded_by.in_(ids)):
        blockers.append("An account here uploaded a lookup sheet.")
    if await _count(session, ChecklistReview, ChecklistReview.decided_by.in_(ids)):
        blockers.append("An account here reviewed a checklist step.")
    return Plan(accounts, steps, blockers)


def describe(plan: Plan) -> list[str]:
    lines: list[str] = []
    for account in plan.accounts:
        user = account.user
        lines.append(f"{user.full_name}  ({user.role}, {user.email})")
        lines += [f"    {count:>5}  {name}" for name, count in account.counts.items()]
    if plan.steps:
        lines.append(f"PROJECT DATA AFFECTED: {plan.projects} project(s), {len(plan.steps)} step(s).")
    else:
        lines.append("Project data affected: none.")
    return lines


async def _rework_step(session: AsyncSession, step: ChecklistStep, ids: list[uuid.UUID]) -> bool:
    """Takes the accounts' work off one step. Returns True when the step itself is to be deleted."""
    evidence = list(
        (await session.scalars(select(ChecklistEvidence).where(ChecklistEvidence.step_id == step.id))).all()
    )
    mine = [e for e in evidence if e.uploaded_by in ids]
    kept = [e for e in evidence if e.uploaded_by not in ids]
    # only the files of the current attempt count towards the step; older ones are history
    mine_now = [e for e in mine if e.attempt == step.attempt]
    kept_now = [e for e in kept if e.attempt == step.attempt]
    if mine:
        # the evidence rows go with their files (ON DELETE CASCADE)
        await session.execute(delete(StoredFile).where(StoredFile.id.in_([e.file_id for e in mine])))
    await session.execute(
        delete(ChecklistComment).where(ChecklistComment.step_id == step.id, ChecklistComment.author_id.in_(ids))
    )

    if step.added_by in ids:
        worked_by_others = bool(
            kept
            or (step.completed_by and step.completed_by not in ids)
            or (step.skipped_by and step.skipped_by not in ids)
            or await _count(session, ChecklistComment, ChecklistComment.step_id == step.id)
        )
        if not worked_by_others:
            return True
        step.added_by, step.added_at, step.add_reason = None, None, None

    undone = step.completed_by in ids or step.skipped_by in ids
    lost_slots = {e.slot for e in mine_now if e.slot} - {e.slot for e in kept_now}
    short = step.evidence_required and step.skipped_at is None and bool(mine_now) and (not kept_now or bool(lost_slots))
    if undone or (step.state == COMPLETE and short):
        step.state = AWAITING if kept_now else PENDING
        step.done, step.progress = False, 0
        step.review_status = None  # nobody has finished it now, so there is nothing to review
        step.completed_at, step.completed_by = None, None
        step.skipped_at, step.skipped_by, step.skip_reason = None, None, None
    elif step.state == AWAITING and mine_now and not kept_now:
        step.state = PENDING
    return False


async def remove(session: AsyncSession, plan: Plan) -> None:
    """Deletes the planned accounts and what depends on them. The caller owns the transaction."""
    ids = plan.ids
    touched = {step for step, _, _ in plan.steps}
    for checklist_id in dict.fromkeys(checklist for _, checklist, _ in plan.steps):
        steps = await checklist_steps(session, checklist_id, lock=True)
        left: list[ChecklistStep] = []
        for step in steps:
            if step.id in touched and await _rework_step(session, step, ids):
                await session.delete(step)
            else:
                left.append(step)
        _renumber(left)
        await session.flush()
        await recalculate(session, left)

    a = ProjectAssignment
    # A handover keeps another engineer's view-only access only while this is set, so it is never emptied
    handovers = await session.scalars(select(a).where(a.handed_over_to.in_(ids), a.engineer_id.not_in(ids)))
    for row in handovers.all():
        row.handed_over_to = row.removed_by if row.removed_by and row.removed_by not in ids else row.assigned_by
    await session.flush()
    await session.execute(delete(a).where(a.engineer_id.in_(ids)))
    await session.execute(update(a).where(a.removed_by.in_(ids)).values(removed_by=None))
    for column in ("created_by", "published_by"):
        await session.execute(
            update(ProjectChecklist).where(getattr(ProjectChecklist, column).in_(ids)).values({column: None})
        )
    await session.execute(
        update(ChecklistReview).where(ChecklistReview.submitted_by.in_(ids)).values(submitted_by=None)
    )
    await session.execute(update(SopVersion).where(SopVersion.published_by.in_(ids)).values(published_by=None))
    await session.execute(delete(Notification).where(Notification.user_id.in_(ids)))
    await session.execute(delete(UserSession).where(UserSession.user_id.in_(ids)))
    await session.execute(delete(RememberedBrowser).where(RememberedBrowser.user_id.in_(ids)))
    emails = [account.user.email for account in plan.accounts]
    await session.execute(delete(LoginAttempt).where(LoginAttempt.email.in_(emails)))
    await session.execute(delete(User).where(User.id.in_(ids)))
    await write_audit(session, plan)


async def write_audit(session: AsyncSession, plan: Plan) -> None:
    """One entry per account in the append-only log: the script, the account's id and name. No email."""
    for account in plan.accounts:
        session.add(
            AuditLog(
                actor_id=None,
                actor_label=ACTOR,
                action="user_deleted_by_script",
                subject_type="user",
                subject_id=str(account.user.id),
                subject_label=account.user.full_name,
            )
        )
    await session.flush()


def _check_apply(plan: Plan, include_project_work: bool) -> None:
    if plan.blockers:
        raise Refused(" ".join(plan.blockers) + " That is Admin work, which this script does not remove.")
    if plan.steps and not include_project_work:
        raise Refused(
            f"These accounts have project work ({', '.join(PROJECT_WORK)}) on {len(plan.steps)} step(s). "
            "Add --include-project-work to remove it too."
        )


async def run(
    url: str,
    environment: str,
    emails: Sequence[str],
    *,
    apply: bool = False,
    include_project_work: bool = False,
    say: Say = print,
    ask: Ask = input,
) -> int:
    """The whole script; returns the exit code. 0 done or dry run, 1 not confirmed, 2 refused."""
    problem = local_problem(url, environment)
    if problem:
        say(f"Refused. {problem}")
        return 2
    wanted = list(dict.fromkeys(normalise_email(e) for e in emails if e.strip()))
    if not wanted:
        say("Refused. Name each account with --email.")
        return 2

    db = create_database(url)
    try:
        async with db.sessions() as session:
            plan = await make_plan(session, wanted)
            shown = describe(plan)
        for line in shown:
            say(line)
        for blocker in plan.blockers:
            say(f"Cannot be applied: {blocker}")
        if not apply:
            say("Dry run: nothing was changed. Add --apply to delete.")
            return 0
        _check_apply(plan, include_project_work)
        try:
            answer = ask(f"Type {WORD} to delete {len(wanted)} account(s): ")
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer != WORD:
            say("Not confirmed. Nothing was changed.")
            return 1

        async with db.sessions() as session, session.begin():
            fresh = await make_plan(session, wanted, lock=True)
            if describe(fresh) != shown:
                raise Refused("The data changed while you were reading. Run the script again.")
            _check_apply(fresh, include_project_work)
            await remove(session, fresh)
        say(f"Done. Deleted {len(wanted)} account(s) in one transaction.")
        return 0
    except Refused as refusal:
        say(f"Refused. {refusal} Nothing was changed.")
        return 2
    finally:
        await db.engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dry run by default; deletes only with --apply and typing DELETE.")
    parser.add_argument("--email", action="append", default=[], help="an account to delete; repeat for each one")
    parser.add_argument("--apply", action="store_true", help="really delete (you are asked to type DELETE)")
    parser.add_argument(
        "--include-project-work",
        action="store_true",
        help="also remove their evidence, comments, completions and added steps",
    )
    args = parser.parse_args(argv)
    load_env(BACKEND / ".env")
    settings = get_settings()
    return asyncio.run(
        run(
            os.environ.get("DATABASE_URL") or settings.database_url,
            os.environ.get("ENVIRONMENT") or settings.environment,
            args.email,
            apply=args.apply,
            include_project_work=args.include_project_work,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
