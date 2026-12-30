"""The review of finished steps (ADR 0014). Whoever has `review_checklist` (an Admin) decides on steps that wait:

- approve one step, or the waiting steps of one checklist together;
- send a step back with a reason: it is pending again on a new attempt, what was done is kept as history, and the
  engineers assigned now are alerted;
- undo an approval with a reason: the step waits for review again.

Every decision is a row in `checklist_reviews` and in the audit log. The project must be in progress. The project row
is locked first, so two people acting at the same moment go one after the other, and each decision names the attempt
the Admin was looking at: work that has been decided on or done again since is refused (409), never decided unseen.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import AppError, not_found
from app.models import ChecklistReview, ChecklistStep, Customer, Project, ProjectChecklist, User
from app.schemas.common import ReviewStepIn, SentBackStepOut, WaitingChecklistOut
from app.services import audit, checklist
from app.services.access import OPEN_STATUS
from app.services.checklist import APPROVED, COMPLETE, PENDING, SENT_BACK, WAITING
from app.services.notifications import notify
from app.services.permissions import require

ACTION = "review_checklist"
APPROVAL_UNDONE = "approval_undone"


async def _review_write(session: AsyncSession, user: User, project: Project) -> None:
    """Every decision starts here: the permission (403), then the project under its row lock, in progress (409)."""
    await require(session, user, ACTION, "Only an Admin can review steps.")
    await checklist.lock_open_project(session, project)


def _reason(text: str, what: str) -> str:
    text = text.strip()
    if not text:
        raise AppError("reason_required", f"Give a reason for {what}.", status=400)
    return text


def _require_status(step: ChecklistStep, wanted: str, attempt: int) -> None:
    """The step must still be as the Admin saw it: in the state the decision is for, and on the same attempt."""
    if not step.applies:
        raise AppError("step_hidden", "This step is not needed on this path.", status=409)
    if step.review_status != wanted:
        now = {
            WAITING: "This step is waiting for review.",
            APPROVED: "This step is already approved.",
            SENT_BACK: "This step was already sent back.",
        }.get(step.review_status or "", "This step is not finished yet.")
        raise AppError("review_changed", now, status=409, reason="Someone may have changed it since you opened it.")
    if step.attempt != attempt:
        raise AppError(
            "review_changed",
            "This step was done again since you opened it. Look at the new work first.",
            status=409,
        )


async def _decide(
    session: AsyncSession,
    user: User,
    project: Project,
    step: ChecklistStep,
    decision: str,
    action: str,
    reason: str | None = None,
    **extra: object,
) -> None:
    """Records the decision, with the work it is about, before the step itself is changed."""
    session.add(
        ChecklistReview(
            id=uuid.uuid4(),
            step_id=step.id,
            project_id=project.id,
            attempt=step.attempt,
            decision=decision,
            reason=reason,
            decided_by=user.id,
            decided_at=datetime.now(UTC),  # the time of the decision, not the start of a request that had to wait
            submitted_by=step.completed_by or step.skipped_by,
            submitted_at=step.completed_at or step.skipped_at,
            skip_reason=step.skip_reason,
            server_name=step.server_name,
            answers=step.answers or {},
        )
    )
    await audit.record(
        session,
        actor=user,
        action=action,
        subject_type="project",
        subject_id=str(project.id),
        subject_label=step.title,
        reason=reason,
        details={
            "stepId": str(step.id),
            "checklistId": str(step.checklist_id),
            "attempt": step.attempt,
            "actor": audit.actor_details(user),
            **extra,
        },
    )


async def approve(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, attempt: int) -> None:
    await _review_write(session, user, project)
    steps, index = await checklist._step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_status(step, WAITING, attempt)
    await _decide(session, user, project, step, APPROVED, "checklist_step_approved")
    step.review_status = APPROVED
    await session.flush()
    await checklist.recalculate(session, steps)  # an approved backup opens the format step again


async def approve_all(
    session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID, wanted: list[ReviewStepIn]
) -> None:
    """Approves the steps the Admin confirmed, all of them or, when one has changed since, none."""
    await _review_write(session, user, project)
    owner = await checklist._own_checklist(session, project, checklist_id)
    if owner.status != "published":
        raise not_found("That checklist does not exist.")
    steps = await checklist.checklist_steps(session, owner.id, lock=True)
    by_id = {s.id: s for s in steps}
    attempts = {w.step_id: w.attempt for w in wanted}
    for step_id, attempt in attempts.items():
        if step_id not in by_id:
            raise not_found("One of these steps does not exist.")
        _require_status(by_id[step_id], WAITING, attempt)
    for step in steps:
        if step.id in attempts:
            await _decide(session, user, project, step, APPROVED, "checklist_step_approved", together=len(attempts))
            step.review_status = APPROVED
    await session.flush()
    await checklist.recalculate(session, steps)


async def send_back(
    session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, attempt: int, reason: str
) -> None:
    """The step is pending again. Its files stay with the attempt they were uploaded for, its answers and server name
    stay to be corrected, and who finished or skipped it, when and why is kept with the decision."""
    await _review_write(session, user, project)
    reason = _reason(reason, "sending this step back")
    steps, index = await checklist._step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_status(step, WAITING, attempt)
    await _decide(session, user, project, step, SENT_BACK, "checklist_step_sent_back", reason)
    step.review_status, step.attempt = SENT_BACK, step.attempt + 1
    step.state, step.done, step.progress = PENDING, False, 0
    step.completed_at, step.completed_by = None, None
    step.skipped_at, step.skipped_by, step.skip_reason = None, None, None
    await session.flush()
    await checklist.recalculate(session, steps)
    for engineer_id in await checklist.current_engineers(session, project):
        notify(
            session,
            user_id=engineer_id,
            type="step_sent_back",
            title="Step sent back",
            message=f'{project.number}: "{step.title}" was sent back. Reason: {reason}',
            project_id=project.id,
        )
    await session.flush()


async def undo_approval(
    session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, attempt: int, reason: str
) -> None:
    await _review_write(session, user, project)
    reason = _reason(reason, "undoing this approval")
    steps, index = await checklist._step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_status(step, APPROVED, attempt)
    await _decide(session, user, project, step, APPROVAL_UNDONE, "checklist_step_approval_undone", reason)
    step.review_status = WAITING
    await session.flush()
    await checklist.recalculate(session, steps)


async def waiting_checklists(session: AsyncSession, user: User) -> list[WaitingChecklistOut]:
    """The published checklists with steps to review, longest waiting first. Only projects in progress: nothing can be
    decided on the others, and their steps show up here again if the project is reopened."""
    await require(session, user, ACTION, "Only an Admin can review steps.")
    waiting = func.count().filter(ChecklistStep.review_status == WAITING)
    since = func.min(func.coalesce(ChecklistStep.completed_at, ChecklistStep.skipped_at)).filter(
        ChecklistStep.review_status == WAITING
    )
    rows = await session.execute(
        select(
            ProjectChecklist,
            Project,
            Customer.name,
            func.count(),
            func.count().filter(ChecklistStep.state == COMPLETE),
            waiting,
            func.count().filter(ChecklistStep.review_status == APPROVED),
            since,
        )
        .join(ChecklistStep, ChecklistStep.checklist_id == ProjectChecklist.id)
        .join(Project, Project.id == ProjectChecklist.project_id)
        .join(Customer, Customer.id == Project.customer_id)
        .where(
            Project.status == OPEN_STATUS,
            ProjectChecklist.status == "published",
            ChecklistStep.applies.is_(True),
        )
        .group_by(ProjectChecklist.id, Project.id, Customer.name)
        .having(waiting > 0)
        .order_by(since.asc().nulls_last(), Project.number, ProjectChecklist.created_at)
    )
    found = rows.all()
    titles: dict[uuid.UUID, dict[str, tuple[int, str | None]]] = {}
    for project_id in {project.id for _, project, *_ in found}:
        titles[project_id] = await checklist._module_places(session, project_id)
    return [
        WaitingChecklistOut(
            project_id=project.id,
            project_number=project.number,
            customer_name=customer,
            checklist_id=owner.id,
            module_ref=owner.module_ref,
            module_type=owner.module_type,
            line_title=titles[project.id].get(owner.module_ref or "", (0, None))[1],
            step_count=total,
            steps_done=done,
            steps_waiting=to_review,
            steps_approved=approved,
            waiting_since=oldest,
        )
        for owner, project, customer, total, done, to_review, approved, oldest in found
    ]


async def sent_back_steps(
    session: AsyncSession, numbered: list[tuple[ProjectChecklist, int, ChecklistStep]]
) -> dict[uuid.UUID, list[SentBackStepOut]]:
    """The steps among these that were sent back and not finished again, by project, with the latest reason. Each comes
    with its checklist and its number in it."""
    back = [(owner, number, step) for owner, number, step in numbered if step.review_status == SENT_BACK]
    if not back:
        return {}
    decided = await session.execute(
        select(ChecklistReview, User.full_name)
        .join(User, User.id == ChecklistReview.decided_by)
        .where(ChecklistReview.step_id.in_([s.id for _, _, s in back]), ChecklistReview.decision == SENT_BACK)
        .order_by(ChecklistReview.decided_at)
    )
    latest: dict[uuid.UUID, tuple[Any, str]] = {r.step_id: (r, name) for r, name in decided.all()}
    out: dict[uuid.UUID, list[SentBackStepOut]] = {}
    for owner, number, step in back:
        review, name = latest[step.id]
        out.setdefault(step.project_id, []).append(
            SentBackStepOut(
                step_id=step.id,
                checklist_id=owner.id,
                number=number,
                title=step.title,
                module_type=owner.module_type,
                reason=review.reason,
                sent_back_by_name=name,
                sent_back_at=review.decided_at,
            )
        )
    return out
