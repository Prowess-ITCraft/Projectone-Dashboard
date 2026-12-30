"""A project's checklists (one per module): their steps, the order they are done in, evidence and comments.

Rules, all enforced here and not on the screen:
- A project has one checklist per module. It is a draft the Admin edits, then published; engineers see and act on
  published checklists only, and publishing alerts the assigned engineers (ADR 0008).
- Steps are done in strict order inside one checklist (installation steps by position, then configuration steps). A
  step is locked until the step before it in the same checklist is complete.
- A step goes pending -> awaiting evidence (the engineer marks it done) -> complete (the engineer finishes it, which
  needs at least one evidence file). Unticking an awaiting step returns it to pending and removes its evidence.
- Evidence can be added and removed (by whoever uploaded it) only while the step awaits evidence. A complete step's
  evidence is locked, and an engineer cannot un-complete it.
- A finished step (completed or skipped) waits for review. An Admin approves it or sends it back (`services/review.py`,
  ADR 0014). Nobody waits for the review: the next step is open at once. A step that was sent back is pending again on
  a new `attempt`; it can be redone whatever comes after it, and holds up no later step (the one exception, a backup
  before a step that erases data, is in `domain/reconfiguration.py`). Evidence belongs to the attempt it was uploaded
  for: only the current attempt's files count, the older ones are history and are never deleted.
- Comments can be added on any unlocked step, even a complete one, and are never edited or deleted.
- A step whose `evidence_required` is false can be finished without a file; every other rule is the same.
- A checklist is generated as a draft from the published SOP (`generate_checklist`), as a copy (ADR 0007).
- On a published checklist the Admin can still add steps and edit their text, but delete or move only steps that are
  pending with no evidence or comments.
- An assigned engineer can add an extra step to a PUBLISHED checklist (`add_step`), after a step he names, with a
  mandatory reason of at least 10 characters. It always needs evidence, is marked with who added it, when and why
  (set by the server, the reason never edited), and cannot go before a completed step. He may move only steps he added
  that are not complete, and delete one only while it is untouched; he cannot edit any step. Positions stay 1..n in
  each phase.
- Every write, the engineer's and the Admin's, is refused with 409 project_locked unless the project is in progress.
  Reads stay allowed. An engineer's write also needs a CURRENT assignment (403 otherwise): an engineer who was on the
  project before (handed over or removed) can read it, whatever its status, but not change it.
- Reset takes a started step back to pending. A finished step is never reset: it is sent back instead.
- Structure changes (add, edit, reorder, delete, reset) belong to `manage_checklist`, which only an
  Admin has.
"""

import asyncio
import base64
import binascii
import csv
import hashlib
import io
import re
import uuid
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.config import Settings
from app.domain import draft_options, firewall_brand, reconfiguration, step_fields, step_settings
from app.domain import evidence as kinds
from app.domain import work_type as work_types
from app.errors import AppError, forbidden, not_found
from app.models import (
    ChecklistComment,
    ChecklistEvidence,
    ChecklistReview,
    ChecklistStep,
    Customer,
    Project,
    ProjectAssignment,
    ProjectChecklist,
    ProjectRecord,
    StoredFile,
    User,
)
from app.schemas.common import (
    AddedStepIn,
    ChecklistOut,
    ChecklistStepOut,
    ChecklistSummaryOut,
    CommentOut,
    DraftOptionOut,
    DraftOptionSourceOut,
    DraftOptionsOut,
    EvidenceLimitsOut,
    EvidenceOut,
    PathOut,
    ReviewOut,
    StepIn,
    StepLookupOut,
    StepPatch,
    StepSettingsOut,
    WorkTypeSuggestionOut,
)
from app.services import audit
from app.services.access import assigned_project_ids, sees_all_projects
from app.services.notifications import notify, users_who_can
from app.services.permissions import can, require
from app.services.sop import ResolvedSop, live_params, params_of, resolve

PHASES = ("installation", "configuration")
PHASE_LABELS = {"installation": "Installation", "configuration": "Configuration"}
PENDING, AWAITING, COMPLETE = "pending", "awaiting_evidence", "complete"
WAITING, APPROVED, SENT_BACK = "waiting", "approved", "sent_back"
REVIEW_LABELS = {WAITING: "Waiting for review", APPROVED: "Approved", SENT_BACK: "Sent back"}
MAX_COMMENT = 2000
MIN_REASON = 10


def limits(settings: Settings) -> EvidenceLimitsOut:
    return EvidenceLimitsOut(
        max_bytes=settings.evidence_max_bytes,
        max_files=settings.evidence_max_files,
        accepted=[ext for k in kinds.KINDS.values() for ext in k.extensions],
        accepted_text=kinds.ACCEPTED_TEXT,
    )


def _order(step: ChecklistStep) -> tuple[int, int]:
    return (PHASES.index(step.phase), step.position)


async def checklist_steps(session: AsyncSession, checklist_id: uuid.UUID, *, lock: bool = False) -> list[ChecklistStep]:
    """The steps of one checklist in the order they are done in."""
    query = select(ChecklistStep).where(ChecklistStep.checklist_id == checklist_id)
    if lock:
        query = query.with_for_update()
    return sorted((await session.execute(query)).scalars(), key=_order)


def _passed(step: ChecklistStep) -> bool:
    """Whether the order may move on past the step: it is finished, or it was finished once and then sent back."""
    return step.state == COMPLETE or step.review_status == SENT_BACK


def _lock_of(steps: list[ChecklistStep], index: int) -> tuple[bool, str | None]:
    """Whether the step is locked, and why. The step before it that applies must be finished; a step that does not
    apply (hidden on this path) never holds up the next one, and a step that was sent back is never locked."""
    before = next((s for s in reversed(steps[:index]) if s.applies), None)
    if not steps[index].applies or before is None or _passed(before) or _passed(steps[index]):
        return False, None
    if before.phase == steps[index].phase:
        number = sum(1 for s in steps[:index] if s.phase == before.phase and s.applies)
        return True, f"Complete step {number} first"
    return True, f"Complete the last {PHASE_LABELS[before.phase]} step first"


def _path_steps(
    steps: list[ChecklistStep], live: dict[tuple[uuid.UUID, str], dict[str, Any]]
) -> list[reconfiguration.PathStep]:
    """The steps as the path rules read them: the saved answers and the step's fields from the live SOP."""
    out: list[reconfiguration.PathStep] = []
    for s in steps:
        params = {} if s.added_by else params_of(live, s.sop_version_id, s.title)
        out.append(
            reconfiguration.PathStep(
                s.step_key,
                s.path_group,
                s.state == COMPLETE,
                s.answers or {},
                step_fields.fields_of(params),
                sent_back=s.review_status == SENT_BACK,
                unapproved_redo=s.attempt > 1 and s.review_status != APPROVED,
                erases_data=step_settings.erases_data(params),
            )
        )
    return out


def _path_out(checklist_id: uuid.UUID, result: reconfiguration.PathResult) -> PathOut | None:
    if not result.active:
        return None
    start = result.recommended_start
    return PathOut(
        checklist_id=checklist_id,
        recommended_start=start,
        recommended_start_label=reconfiguration.START_LABELS.get(start) if start else None,
        severity=result.severity,
        reason=result.reason,
        badges=result.badges,
        blocked_count=result.blocked_count,
    )


async def recalculate(session: AsyncSession, steps: list[ChecklistStep]) -> reconfiguration.PathResult:
    """Works out again, from the saved answers, which steps of one checklist apply and which are blocked, and stores
    it on the steps. `steps` are the checklist's steps in order. Called after every answer and every change of a
    step's state, so the stored values are never older than the answers."""
    live = await live_params(session, {s.sop_version_id for s in steps if s.sop_version_id and not s.added_by})
    result = reconfiguration.evaluate(_path_steps(steps, live))
    for step, verdict in zip(steps, result.verdicts, strict=True):
        step.applies, step.blocked_reason = verdict.applies, verdict.blocked_reason
    await session.flush()
    return result


def _clean_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\x7f/\\]", "", name).strip()
    return name[:200] or "evidence"


def project_open(project: Project) -> None:
    if project.status != "in_progress":
        raise AppError("project_locked", "This project is not in progress, so it cannot be changed.", status=409)


async def lock_open_project(session: AsyncSession, project: Project) -> None:
    """The guard for every Admin write on a checklist: lock the project row and read it again, so its status is the
    current one and not what was read earlier in the request, then refuse unless it is in progress. A status change
    made at the same moment either finishes first (and is seen here) or waits for this write."""
    await session.refresh(project, with_for_update=True)
    project_open(project)


async def _must_be_assigned(session: AsyncSession, user: User, project: Project) -> None:
    """An engineer changes only a project they are assigned to NOW. Being able to see it is not enough: a handed-over
    engineer sees it, view only."""
    if await sees_all_projects(session, user):
        return
    if project.id not in await assigned_project_ids(session, user):
        raise forbidden(
            "This project is view only for you.",
            reason="It is no longer assigned to you, so you can read it but not change it.",
        )


async def _engineer_write(session: AsyncSession, user: User, project: Project, action: str, message: str) -> None:
    """The one check every non-Admin step action starts with: the role may do it (403), the user is assigned to this
    project now (403), and the project, read again under its row lock, is in progress (409). The assignment is checked
    again under the lock, so a handover made at the same moment is seen."""
    await require(session, user, action, message)
    await _must_be_assigned(session, user, project)
    await lock_open_project(session, project)
    await _must_be_assigned(session, user, project)


# reads


async def _may_see_drafts(session: AsyncSession, user: User) -> bool:
    return await can(session, user, "manage_checklist")


async def _visible(
    session: AsyncSession, user: User, project: Project
) -> list[tuple[ProjectChecklist, list[ChecklistStep]]]:
    """The checklists the user may see, oldest first, each with its steps in the order they are done in. An Admin sees
    drafts and published checklists; an engineer only published ones. The lock chain runs inside one checklist, so one
    module's steps never wait for another's."""
    query = select(ProjectChecklist).where(ProjectChecklist.project_id == project.id)
    if not await _may_see_drafts(session, user):
        query = query.where(ProjectChecklist.status == "published")
    owners = list((await session.execute(query.order_by(ProjectChecklist.created_at, ProjectChecklist.id))).scalars())
    rows = list(
        (
            await session.execute(select(ChecklistStep).where(ChecklistStep.checklist_id.in_([o.id for o in owners])))
        ).scalars()
    )
    return [(o, sorted((r for r in rows if r.checklist_id == o.id), key=_order)) for o in owners]


async def _module_places(session: AsyncSession, project_id: uuid.UUID) -> dict[str, tuple[int, str | None]]:
    """Each module of the project: its place on the Admin's page and, when another module has the same type, the title
    of its order line, which is how that page tells the two apart. It follows what the Admin's screen does with the
    same records: modules by `createdAt`, ties in the order they were saved."""
    query = (
        select(ProjectRecord)
        .where(ProjectRecord.project_id == project_id, ProjectRecord.store.in_(("documents", "lines", "modules")))
        .order_by(ProjectRecord.seq)
    )
    records = list((await session.execute(query)).scalars())
    active = {r.id for r in records if r.store == "documents" and r.data.get("active")}
    active -= {r.id for r in records if r.store == "documents" and r.data.get("pendingDuplicate")}
    titles = {
        r.id: str(r.data.get("title") or "")
        for r in records
        if r.store == "lines" and not r.data.get("archived") and r.data.get("documentId") in active
    }
    modules = sorted((r for r in records if r.store == "modules"), key=lambda r: r.data.get("createdAt") or 0)
    of_type = Counter(r.data.get("moduleType") for r in modules)
    return {
        r.id: (
            place,
            (titles.get(str(r.data.get("productLineId"))) or None) if of_type[r.data.get("moduleType")] > 1 else None,
        )
        for place, r in enumerate(modules)
    }


async def list_checklists(session: AsyncSession, user: User, project: Project) -> list[ChecklistSummaryOut]:
    out: list[ChecklistSummaryOut] = []
    groups = await _visible(session, user, project)
    live = await live_params(
        session, {s.sop_version_id for _, g in groups for s in g if s.sop_version_id and not s.added_by}
    )
    places = await _module_places(session, project.id)
    for owner, steps in groups:
        shown = [st for st in steps if st.applies]  # a step hidden on this path is not counted
        place, line_title = places.get(owner.module_ref or "", (None, None))
        out.append(
            ChecklistSummaryOut(
                id=owner.id,
                module_ref=owner.module_ref,
                module_type=owner.module_type,
                work_type=owner.work_type,
                status=owner.status,
                sop_version_id=owner.sop_version_id,
                options=owner.options,
                option_labels={k: draft_options.LABELS[k] for k in owner.options if k in draft_options.LABELS},
                created_at=owner.created_at,
                published_at=owner.published_at,
                step_count=len(shown),
                steps_done=sum(1 for st in shown if st.state == COMPLETE),
                steps_waiting=sum(1 for st in shown if st.review_status == WAITING),
                steps_approved=sum(1 for st in shown if st.review_status == APPROVED),
                steps_sent_back=sum(1 for st in shown if st.review_status == SENT_BACK),
                approved=bool(shown) and all(st.review_status == APPROVED for st in shown),
                path=_path_out(owner.id, reconfiguration.evaluate(_path_steps(steps, live))),
                module_position=place,
                line_title=line_title,
            )
        )
    return out


async def _params_of_step(session: AsyncSession, step: ChecklistStep) -> dict[str, Any]:
    """The live SOP params of one step. A step an engineer added has none."""
    if step.added_by or step.sop_version_id is None:
        return {}
    live = await live_params(session, {step.sop_version_id})
    return params_of(live, step.sop_version_id, step.title)


async def _customer_name(session: AsyncSession, project: Project) -> str:
    customer = await session.get(Customer, project.customer_id)
    return customer.name if customer else ""


async def load(session: AsyncSession, user: User, project: Project, settings: Settings) -> ChecklistOut:
    groups = await _visible(session, user, project)
    steps = [step for _, group in groups for step in group]
    ids = [s.id for s in steps]
    names = dict((await session.execute(select(User.id, User.full_name))).all())
    evidence: dict[uuid.UUID, list[EvidenceOut]] = {}
    earlier: dict[uuid.UUID, list[EvidenceOut]] = {}  # files of the attempts before the current one
    if ids:
        found = await session.execute(
            select(ChecklistEvidence, StoredFile)
            .join(StoredFile, StoredFile.id == ChecklistEvidence.file_id)
            .where(ChecklistEvidence.step_id.in_(ids))
            .order_by(ChecklistEvidence.uploaded_at)
        )
        by_id = {s.id: s for s in steps}
        for ev, file in found.all():
            current = ev.attempt == by_id[ev.step_id].attempt
            (evidence if current else earlier).setdefault(ev.step_id, []).append(
                EvidenceOut(
                    id=ev.id,
                    name=file.name,
                    media_type=file.media_type,
                    size=file.size,
                    uploaded_by_id=ev.uploaded_by,
                    uploaded_by_name=names.get(ev.uploaded_by, ""),
                    uploaded_at=ev.uploaded_at,
                    can_remove=current and ev.uploaded_by == user.id and by_id[ev.step_id].state == AWAITING,
                    slot=ev.slot,
                    attempt=ev.attempt,
                )
            )
    comments: dict[uuid.UUID, list[CommentOut]] = {}
    if ids:
        rows = await session.execute(
            select(ChecklistComment).where(ChecklistComment.step_id.in_(ids)).order_by(ChecklistComment.created_at)
        )
        for c in rows.scalars():
            comments.setdefault(c.step_id, []).append(
                CommentOut(
                    id=c.id,
                    body=c.body,
                    author_id=c.author_id,
                    author_name=names.get(c.author_id, ""),
                    created_at=c.created_at,
                )
            )
    reviews: dict[uuid.UUID, list[ReviewOut]] = {}
    if ids:
        decided = await session.execute(
            select(ChecklistReview)
            .where(ChecklistReview.step_id.in_(ids))
            .order_by(ChecklistReview.decided_at, ChecklistReview.id)
        )
        for r in decided.scalars():
            reviews.setdefault(r.step_id, []).append(
                ReviewOut(
                    id=r.id,
                    attempt=r.attempt,
                    decision=r.decision,
                    reason=r.reason,
                    decided_by_name=names.get(r.decided_by, ""),
                    decided_at=r.decided_at,
                    submitted_by_name=names.get(r.submitted_by, "") if r.submitted_by else None,
                    submitted_at=r.submitted_at,
                    skip_reason=r.skip_reason,
                    server_name=r.server_name,
                    answers=r.answers or {},
                )
            )
    # read live, never copied into the checklist; a step an engineer added has none
    live = await live_params(session, {s.sop_version_id for s in steps if s.sop_version_id and not s.added_by})
    customer_name = await _customer_name(session, project)
    out: list[ChecklistStepOut] = []
    paths: list[PathOut] = []
    for owner, group in groups:
        path = _path_out(owner.id, reconfiguration.evaluate(_path_steps(group, live)))
        if path:
            paths.append(path)
        for i, s in enumerate(group):
            locked, reason = _lock_of(group, i)
            if s.blocked_reason:
                locked, reason = True, s.blocked_reason
            params = {} if s.added_by else params_of(live, s.sop_version_id, s.title)
            lookup = step_settings.lookup_of(params)
            settings_out = step_settings.settings(params, customer_name)
            out.append(
                ChecklistStepOut(
                    id=s.id,
                    checklist_id=owner.id,
                    module_ref=owner.module_ref,
                    module_type=owner.module_type,
                    checklist_status=owner.status,
                    phase=s.phase,
                    position=s.position,
                    title=s.title,
                    evidence_required=s.evidence_required,
                    # with separate fields the hint must name the fields shown now, not the ones of the copy
                    evidence_hint=params["_hint"] if step_settings.slots_of(params) else s.evidence_hint,
                    sop_version_id=s.sop_version_id,
                    sop_step_id=s.sop_step_id,
                    state=s.state,
                    done=s.state == COMPLETE,
                    locked=locked,
                    locked_reason=reason,
                    start_date=s.start_date,
                    end_date=s.end_date,
                    progress=100 if s.state == COMPLETE else s.progress,
                    instructions=s.instructions,
                    added_by_id=s.added_by,
                    added_by_name=names.get(s.added_by, "") if s.added_by else None,
                    added_at=s.added_at,
                    add_reason=s.add_reason,
                    completed_by_id=s.completed_by,
                    completed_by_name=names.get(s.completed_by, "") if s.completed_by else None,
                    completed_at=s.completed_at,
                    evidence=evidence.get(s.id, []),
                    comments=comments.get(s.id, []),
                    review_status=s.review_status,
                    attempt=s.attempt,
                    reviews=reviews.get(s.id, []),
                    earlier_evidence=earlier.get(s.id, []),
                    lookup=StepLookupOut.model_validate(lookup) if lookup else None,
                    settings=StepSettingsOut.model_validate(settings_out) if settings_out else None,
                    server_name=s.server_name,
                    skipped_by_name=names.get(s.skipped_by, "") if s.skipped_by else None,
                    skipped_at=s.skipped_at,
                    skip_reason=s.skip_reason,
                    answers=s.answers or {},
                    applies=s.applies,
                    blocked_reason=s.blocked_reason,
                    path_group=s.path_group,
                    step_key=s.step_key,
                )
            )
    return ChecklistOut(limits=limits(settings), steps=out, paths=paths)


async def evidence_file(session: AsyncSession, user: User, project: Project, evidence_id: uuid.UUID) -> StoredFile:
    """An evidence file of this project. Whoever cannot manage checklists (an engineer) may open only the evidence of a
    step in a published checklist; anything else is answered as not found."""
    query = (
        select(StoredFile)
        .options(undefer(StoredFile.content))
        .join(ChecklistEvidence, ChecklistEvidence.file_id == StoredFile.id)
        .join(ChecklistStep, ChecklistStep.id == ChecklistEvidence.step_id)
        .join(ProjectChecklist, ProjectChecklist.id == ChecklistStep.checklist_id)
        .where(ChecklistEvidence.id == evidence_id, ChecklistEvidence.project_id == project.id)
    )
    if not await _may_see_drafts(session, user):
        query = query.where(ProjectChecklist.status == "published")
    file = (await session.execute(query)).scalar_one_or_none()
    if file is None:
        raise not_found("That file does not exist.")
    return file


async def evidence_download(session: AsyncSession, user: User, project: Project, evidence_id: uuid.UUID) -> StoredFile:
    """An evidence file to save. Only an Admin may: an engineer, handed over or not, reads evidence in the page."""
    # looked up first, so a draft's evidence stays "not found" for an engineer
    file = await evidence_file(session, user, project, evidence_id)
    await require(session, user, "manage_checklist", "Only an Admin can download evidence.")
    return file


def _csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    # a cell starting with one of these would be run as a formula by a spreadsheet
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


async def export_csv(session: AsyncSession, user: User, project: Project, settings: Settings) -> str:
    await require(session, user, "manage_checklist", "Only an Admin can export the checklist.")
    data = await load(session, user, project, settings)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["Phase", "SN", "Task", "Status", "Start date", "End date", "Progress", "Evidence", "Comments", "Review"]
    )
    counts: dict[str, int] = {}
    for s in data.steps:
        if not s.applies:
            continue  # hidden on this path: not on the sheet, not counted
        counts[s.phase] = counts.get(s.phase, 0) + 1
        row = [
            PHASE_LABELS[s.phase],
            counts[s.phase],
            s.title,
            "skipped" if s.skipped_at else s.state,
            s.start_date,
            s.end_date,
            s.progress,
            len(s.evidence),
            len(s.comments),
            REVIEW_LABELS[s.review_status] if s.review_status else "",
        ]
        writer.writerow([_csv_cell(c) for c in row])
    return out.getvalue()


# the engineer's three actions


async def _step(
    session: AsyncSession, project: Project, step_id: uuid.UUID, *, published_only: bool = False
) -> tuple[list[ChecklistStep], int]:
    """The step and the steps of its own checklist (the order and the locks are per checklist). With `published_only`,
    a step of a draft checklist is answered as not found: engineers never act on a draft."""
    owner_id = (
        await session.execute(
            select(ChecklistStep.checklist_id).where(
                ChecklistStep.id == step_id, ChecklistStep.project_id == project.id
            )
        )
    ).scalar_one_or_none()
    owner = await session.get(ProjectChecklist, owner_id) if owner_id else None
    if owner is None or (published_only and owner.status != "published"):
        raise not_found("That step does not exist.")
    steps = await checklist_steps(session, owner.id, lock=True)
    index = next((i for i, s in enumerate(steps) if s.id == step_id), None)
    if index is None:
        raise not_found("That step does not exist.")
    return steps, index


async def _checklist_of(session: AsyncSession, step: ChecklistStep) -> ProjectChecklist:
    return await session.get_one(ProjectChecklist, step.checklist_id)


async def _own_checklist(session: AsyncSession, project: Project, checklist_id: uuid.UUID) -> ProjectChecklist:
    """A checklist of this project, locked for the change. Anything else is not found."""
    owner = (
        await session.execute(
            select(ProjectChecklist)
            .where(ProjectChecklist.id == checklist_id, ProjectChecklist.project_id == project.id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if owner is None:
        raise not_found("That checklist does not exist.")
    return owner


async def _in_use(session: AsyncSession, step: ChecklistStep) -> bool:
    """Whether engineers' work hangs on the step: it has moved on from pending, was sent back, or has a server name,
    evidence or comments."""
    if step.state != PENDING or step.attempt > 1 or step.server_name or step.answers:
        return True
    if await _count_evidence(session, step):
        return True
    found = await session.execute(
        select(func.count()).select_from(ChecklistComment).where(ChecklistComment.step_id == step.id)
    )
    return found.scalar_one() > 0


async def _require_free(session: AsyncSession, owner: ProjectChecklist, steps: list[ChecklistStep], what: str) -> None:
    """On a published checklist a step can be deleted or moved only while nothing hangs on it (ADR 0008)."""
    if owner.status != "published":
        return
    for step in steps:
        if await _in_use(session, step):
            raise AppError(
                "step_in_use",
                f"This step cannot be {what}: it has already been started, or has evidence or comments.",
                status=409,
                reason=f"A published step can only be {what} while it is pending with no evidence or comments.",
            )


def _require_open(step: ChecklistStep) -> None:
    """Nothing is written on a step that is hidden on this path, or blocked (reconfiguration checklists)."""
    if not step.applies:
        raise AppError(
            "step_hidden",
            "This step is not needed on this path.",
            status=409,
            reason="The answers on earlier steps say it does not apply.",
        )
    if step.blocked_reason:
        raise AppError("step_blocked", "This step is blocked.", status=409, reason=step.blocked_reason)


def _require_unlocked(steps: list[ChecklistStep], index: int) -> None:
    _require_open(steps[index])
    locked, reason = _lock_of(steps, index)
    if locked:
        raise AppError("step_locked", "This step is locked.", status=409, reason=reason)


async def _drop_evidence(session: AsyncSession, step: ChecklistStep) -> None:
    """Deletes the files of the current attempt. The files of earlier attempts are history and stay."""
    file_ids = (await session.execute(_evidence_of(step, ChecklistEvidence.file_id))).scalars().all()
    if file_ids:
        # the evidence rows go with their files (ON DELETE CASCADE)
        await session.execute(delete(StoredFile).where(StoredFile.id.in_(file_ids)))


def _evidence_of(step: ChecklistStep, what: Any) -> Select[Any]:
    """The evidence that counts for a step: the files of its current attempt."""
    return (
        select(what)
        .select_from(ChecklistEvidence)
        .where(ChecklistEvidence.step_id == step.id, ChecklistEvidence.attempt == step.attempt)
    )


async def _count_evidence(session: AsyncSession, step: ChecklistStep, slot: str | None = None) -> int:
    """The files of a step's current attempt, or with `slot` only those of that evidence field."""
    query = _evidence_of(step, func.count())
    if slot is not None:
        query = query.where(ChecklistEvidence.slot == slot)
    return int((await session.execute(query)).scalar_one())


async def _note(
    session: AsyncSession,
    user: User,
    project: Project,
    step: ChecklistStep,
    action: str,
    **extra: object,
) -> None:
    await audit.record(
        session,
        actor=user,
        action=action,
        subject_type="project",
        subject_id=str(project.id),
        subject_label=step.title,
        details={"stepId": str(step.id), "actor": audit.actor_details(user), **extra},
    )


def _where(step: ChecklistStep) -> dict[str, object]:
    return {"phase": step.phase, "position": step.position}


async def _require_entries(session: AsyncSession, user: User, project: Project, step: ChecklistStep) -> None:
    """What the step's settings ask for before it can be finished: a file in every slot, and a server name. When no
    name was saved, the suggested one is worked out here from the project's customer and stored; the browser sends no
    name with a completion."""
    params = await _params_of_step(session, step)
    gaps = step_fields.missing(step_fields.fields_of(params), step.answers or {})
    if gaps:
        raise AppError("answers_required", f"Answer: {'; '.join(gaps)}.", status=409)
    slots = step_settings.slots_of(params)
    if slots:
        used = set((await session.execute(_evidence_of(step, ChecklistEvidence.slot))).scalars().all())
        missing = [s["label"] for s in slots if s["key"] not in used]
        if missing:
            raise AppError("evidence_required", f"Add a file for: {'; '.join(missing)}.", status=409)
    if step_settings.asks_server_name(params) and not step.server_name:
        suggested = step_settings.suggested_name(params, await _customer_name(session, project))
        if not suggested:
            raise AppError(
                "server_name_required",
                "This project has no customer name. Type a server name and save it, then complete the step.",
                status=409,
            )
        if step.evidence_required and await _count_evidence(session, step) < 1:
            return  # the completion is refused for the missing evidence, so nothing is stored
        step.server_name = suggested
        await _note(session, user, project, step, "server_name_saved", source="suggested")


async def save_server_name(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, name: str) -> None:
    """The currently assigned engineer saves the name on a step that asks for one, until it is completed."""
    await _engineer_write(session, user, project, "complete_step", "Your role cannot fill in checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_unlocked(steps, index)
    if step.state == COMPLETE:
        raise AppError("step_complete", "This step is already complete.", status=409)
    if not step_settings.asks_server_name(await _params_of_step(session, step)):
        raise AppError("no_server_name", "This step does not ask for a server name.", status=409)
    name = name.strip()
    problem = step_settings.name_problem(name)
    if problem:
        raise AppError("invalid_server_name", problem, status=400)
    step.server_name = name
    await _note(session, user, project, step, "server_name_saved", source="typed")
    await session.flush()


async def save_answers(
    session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, raw: dict[str, Any]
) -> None:
    """The currently assigned engineer saves the answers to a step's questions. They replace what was saved, are
    checked against the step's fields, and are fixed once the step is complete (only an Admin reset reopens it). The
    path through the checklist is worked out again from them. The log gets who, when and which questions, never the
    answers themselves."""
    await _engineer_write(session, user, project, "complete_step", "Your role cannot fill in checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_unlocked(steps, index)
    if step.state == COMPLETE:
        raise AppError(
            "step_complete",
            "This step is complete, so its answers are fixed.",
            status=409,
            reason="An Admin can send the step back so it can be answered again.",
        )
    fields = step_fields.fields_of(await _params_of_step(session, step))
    if not fields:
        raise AppError("no_questions", "This step asks no questions.", status=409)
    answers, problem = step_fields.clean(fields, raw)
    if problem:
        raise AppError("invalid_answer", problem, status=400)
    step.answers = answers
    await session.flush()
    result = await recalculate(session, steps)
    await _note(
        session,
        user,
        project,
        step,
        "checklist_answers_saved",
        fields=sorted(answers),
        recommendedStart=result.recommended_start,
        severity=result.severity,
    )


async def skip(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, reason: str) -> None:
    """Skips an optional step that has not been started, with a reason. It then counts as done. There is no undo for
    the engineer."""
    await _engineer_write(session, user, project, "complete_step", "Your role cannot skip checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_open(step)
    if not step_settings.can_skip(await _params_of_step(session, step)):
        raise AppError("not_skippable", "Only an optional step can be skipped.", status=409)
    if step.state != PENDING:
        raise AppError("step_started", "A step can be skipped only before it is started.", status=409)
    waiting = next((i for i, s in enumerate(steps[:index]) if s.applies and not _passed(s)), None)
    if step.review_status == SENT_BACK:
        waiting = None  # it can be redone whatever is around it
    if waiting is not None:
        number = sum(1 for s in steps[: waiting + 1] if s.applies)
        raise AppError("step_locked", f"Finish step {number} first.", status=409)
    reason = reason.strip()
    if len(reason) < MIN_REASON:
        raise AppError(
            "reason_required", f"Give a reason of at least {MIN_REASON} characters for skipping.", status=400
        )
    step.state, step.done, step.progress = COMPLETE, True, 100
    step.skipped_at, step.skipped_by, step.skip_reason = datetime.now(UTC), user.id, reason
    again = _submit(step)
    # the reason itself is kept on the step only, never in the log
    await _note(session, user, project, step, "step_skipped", reasonLength=len(reason), attempt=step.attempt)
    await session.flush()
    await recalculate(session, steps)
    await _alert_reviewers(session, project, steps, step if again else None)


def _submit(step: ChecklistStep) -> bool:
    """A step was just finished, so it waits for review. Returns whether it had been sent back before."""
    again = step.review_status == SENT_BACK
    step.review_status = WAITING
    return again


async def _alert_reviewers(
    session: AsyncSession, project: Project, steps: list[ChecklistStep], redone: ChecklistStep | None = None
) -> None:
    """Tells the active Admins that there is something to review: when a step that was sent back is finished again, and
    once per checklist when every step is completed or skipped. One change gives each of them at most one alert."""
    if not steps:
        return
    owner = await _checklist_of(session, steps[0])
    shown = [s for s in steps if s.applies]
    ready = owner.status == "published" and owner.ready_alerted_at is None and all(s.state == COMPLETE for s in shown)
    ready = ready and bool(shown)
    if ready:
        owner.ready_alerted_at = datetime.now(UTC)
    if redone is None and not ready:
        return
    label = f"{project.number}, {_label_of(owner, project)}" if owner.module_type else project.number
    if redone is not None:
        kind, title = "step_resubmitted", "Sent-back step done again"
        message = f'{label}: "{redone.title}" was done again and is ready for review.'
        if ready:
            message += " Every step is now done."
    else:
        kind, title = "checklist_ready", "Checklist ready for review"
        message = f"{label}: every step is done and ready for review."
    for user_id in await users_who_can(session, "review_checklist"):
        notify(session, user_id=user_id, type=kind, title=title, message=message, project_id=project.id)
    await session.flush()


async def complete(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID) -> None:
    """Marks a pending step done (it then awaits evidence), or finishes an awaiting step that has evidence."""
    await _engineer_write(session, user, project, "complete_step", "Your role cannot complete checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_unlocked(steps, index)
    if step.state == COMPLETE:
        raise AppError("step_complete", "This step is already complete.", status=409)
    if step.state == PENDING:
        step.state = AWAITING
        await _note(session, user, project, step, "checklist_step_marked_done")
    else:
        await _require_entries(session, user, project, step)
        if step.evidence_required and await _count_evidence(session, step) < 1:
            raise AppError("evidence_required", "Upload at least one evidence file to complete this step.", status=409)
        step.state, step.done, step.progress = COMPLETE, True, 100
        step.completed_at, step.completed_by = datetime.now(UTC), user.id
        again = _submit(step)
        await _note(session, user, project, step, "checklist_step_completed", attempt=step.attempt)
        await session.flush()
        await recalculate(session, steps)  # a finished format step unblocks what came after it
        await _alert_reviewers(session, project, steps, step if again else None)
    await session.flush()


async def untick(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID) -> None:
    """Takes a step that awaits evidence back to pending, removing its evidence. A complete step cannot be taken back
    by an engineer."""
    await _engineer_write(session, user, project, "complete_step", "Your role cannot change checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    if step.state == COMPLETE:
        raise forbidden("A complete step cannot be undone.", reason="Only an Admin can send it back.")
    _require_open(step)
    if step.state == AWAITING:
        await _drop_evidence(session, step)
        step.state = PENDING
        await _note(session, user, project, step, "checklist_step_unticked")
        await session.flush()


async def _converted(settings: Settings, content: bytes) -> bytes:
    """A HEIC upload as the JPEG to store, within the same size limit as the original."""
    try:
        # decoding takes a while, so not on the event loop
        jpeg = await asyncio.to_thread(kinds.heic_to_jpeg, content, settings.evidence_max_megapixels * 1_000_000)
    except kinds.TooManyPixels as exc:
        raise AppError(
            "image_too_large",
            f"The photo is too large: at most {settings.evidence_max_megapixels} megapixels.",
            status=400,
        ) from exc
    except kinds.BrokenImage as exc:
        raise AppError("invalid_image", "The HEIC photo could not be read. It may be damaged.", status=415) from exc
    if len(jpeg) > settings.evidence_max_bytes:
        raise AppError(
            "file_too_large",
            f"As a JPG this photo is larger than {settings.evidence_max_mb} MB. Save a smaller copy and add that.",
            status=413,
        )
    return jpeg


async def add_evidence(
    session: AsyncSession,
    user: User,
    settings: Settings,
    project: Project,
    step_id: uuid.UUID,
    name: str,
    content_b64: str,
    slot: str | None = None,
) -> None:
    await _engineer_write(session, user, project, "upload_evidence", "Your role cannot upload evidence.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    _require_unlocked(steps, index)
    if step.state != AWAITING:
        raise AppError(
            "step_not_awaiting_evidence",
            "Evidence can only be added while a step is marked done and awaiting evidence.",
            status=409,
        )
    slots = [s["key"] for s in step_settings.slots_of(await _params_of_step(session, step))]
    if slots and slot not in slots:
        raise AppError("unknown_slot", "Choose which evidence field this file belongs to.", status=400)
    if not slots and slot is not None:
        raise AppError("unknown_slot", "This step has no separate evidence fields.", status=400)
    # a step with separate fields allows that many files in each field; files with no field use up none of it
    if await _count_evidence(session, step, slot) >= settings.evidence_max_files:
        where = "Each evidence field" if slot else "A step"
        raise AppError(
            "too_many_files", f"{where} can have at most {settings.evidence_max_files} evidence files.", status=409
        )
    # the encoded text is about a third larger than the file; refuse an oversized one before decoding it
    if len(content_b64) > settings.evidence_max_bytes * 4 // 3 + 8:
        raise _too_large(settings)
    try:
        content = base64.b64decode(content_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise AppError("invalid_file", "The file could not be read.", status=400) from exc
    if not content:
        raise AppError("invalid_file", "The file is empty.", status=400)
    if len(content) > settings.evidence_max_bytes:
        raise _too_large(settings)
    name = _clean_name(name)
    kind = kinds.check(name, content)
    if kind is None:
        raise AppError(
            "unsupported_file",
            f"Only {kinds.ACCEPTED_TEXT} files are accepted, and the file must be what it says it is.",
            status=415,
        )
    media_type = kind.media_type
    if kind.key == "heic":
        content = await _converted(settings, content)
        name, media_type = kinds.jpg_name(name), kinds.KINDS["jpeg"].media_type
    file = StoredFile(
        id=uuid.uuid4(),
        project_id=project.id,
        name=name,
        media_type=media_type,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        content=content,
    )
    session.add(file)
    await session.flush()
    session.add(
        ChecklistEvidence(
            id=uuid.uuid4(),
            step_id=step.id,
            project_id=project.id,
            file_id=file.id,
            uploaded_by=user.id,
            slot=slot,
            attempt=step.attempt,
        )
    )
    await _note(session, user, project, step, "checklist_evidence_added")
    await session.flush()


def _too_large(settings: Settings) -> AppError:
    return AppError("file_too_large", f"This file is larger than {settings.evidence_max_mb} MB.", status=413)


async def remove_evidence(
    session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, evidence_id: uuid.UUID
) -> None:
    await _engineer_write(session, user, project, "upload_evidence", "Your role cannot remove evidence.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    row = (
        await session.execute(
            select(ChecklistEvidence).where(ChecklistEvidence.id == evidence_id, ChecklistEvidence.step_id == step.id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise not_found("That file does not exist.")
    if step.state == COMPLETE:
        raise forbidden("Evidence on a complete step is locked.", reason="Only an Admin can send the step back.")
    if row.attempt != step.attempt:
        raise forbidden("This file was already reviewed, so it is kept.", reason="Add new evidence instead.")
    _require_open(step)
    if row.uploaded_by != user.id:
        raise forbidden("You can only remove files you uploaded.")
    await session.execute(delete(StoredFile).where(StoredFile.id == row.file_id))
    await _note(session, user, project, step, "checklist_evidence_removed")
    await session.flush()


async def add_comment(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, body: str) -> None:
    await _engineer_write(session, user, project, "comment_step", "Your role cannot comment on checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    _require_unlocked(steps, index)
    body = body.strip()
    if not body:
        raise AppError("invalid_comment", "Write a comment first.", status=400)
    session.add(
        ChecklistComment(id=uuid.uuid4(), step_id=steps[index].id, project_id=project.id, author_id=user.id, body=body)
    )
    await session.flush()


# the Admin's controls


async def whole_project_checklist(
    session: AsyncSession, user: User, project: Project, work_type: str = "new"
) -> ProjectChecklist:
    """The project's whole-project checklist (no module), created published when there is none yet."""
    found = (
        await session.execute(
            select(ProjectChecklist).where(
                ProjectChecklist.project_id == project.id, ProjectChecklist.module_ref.is_(None)
            )
        )
    ).scalar_one_or_none()
    if found is not None:
        return found
    now = datetime.now(UTC)
    made = ProjectChecklist(
        id=uuid.uuid4(),
        project_id=project.id,
        work_type=work_type,
        status="published",
        created_by=user.id,
        published_at=now,
        published_by=user.id,
    )
    session.add(made)
    await session.flush()
    return made


async def _need_admin(session: AsyncSession, user: User, project: Project) -> None:
    """Every Admin write starts here: the user must be an Admin (403), and the project, read again under a row lock,
    must be in progress (409)."""
    await require(session, user, "manage_checklist", "Only an Admin can change the checklist.")
    await lock_open_project(session, project)


async def create_step(
    session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID, body: StepIn
) -> ChecklistStep:
    """Adds a step at the end of its phase. Allowed on a draft and on a published checklist."""
    await _need_admin(session, user, project)
    owner = await _own_checklist(session, project, checklist_id)
    last = (
        await session.execute(
            select(func.max(ChecklistStep.position)).where(
                ChecklistStep.checklist_id == owner.id, ChecklistStep.phase == body.phase
            )
        )
    ).scalar_one()
    step = ChecklistStep(
        id=uuid.uuid4(),
        project_id=project.id,
        checklist_id=owner.id,
        phase=body.phase,
        position=(last or 0) + 1,
        title=body.title.strip(),
        start_date=body.start_date,
        end_date=body.end_date,
        progress=body.progress,
    )
    session.add(step)
    await session.flush()
    await _note(session, user, project, step, "checklist_step_added", to=_where(step), addedBy="admin")
    return step


async def update_step(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, body: StepPatch) -> None:
    """Edits a step. Its text, dates and progress can change on a draft and on a published checklist; moving it to the
    other phase counts as a move, so on a published checklist it needs a step nothing hangs on."""
    await _need_admin(session, user, project)
    steps, index = await _step(session, project, step_id)
    step = steps[index]
    changes = body.model_dump(exclude_unset=True)
    if "phase" in changes and changes["phase"] is not None and changes["phase"] != step.phase:
        await _require_free(session, await _checklist_of(session, step), [step], "moved")
        last = (
            await session.execute(
                select(func.max(ChecklistStep.position)).where(
                    ChecklistStep.checklist_id == step.checklist_id, ChecklistStep.phase == changes["phase"]
                )
            )
        ).scalar_one()
        step.phase, step.position = changes["phase"], (last or 0) + 1
    for field in ("title", "instructions", "start_date", "end_date", "progress"):
        if field in changes and (changes[field] is not None or field in ("start_date", "end_date")):
            setattr(step, field, changes[field].strip() if field in ("title", "instructions") else changes[field])
    # the reason an engineer gave for adding a step is never edited: it is not a field of the patch
    await _note(session, user, project, step, "checklist_step_edited", fields=sorted(changes))
    await session.flush()


async def _remove_step(
    session: AsyncSession, user: User, project: Project, steps: list[ChecklistStep], step: ChecklistStep
) -> None:
    """Deletes the step with its evidence, writes the audit entry (who, which step, its old position, and the reason
    when an engineer added it) and closes the gap so positions stay 1..n in each phase."""
    await _drop_evidence(session, step)
    await _note(
        session,
        user,
        project,
        step,
        "checklist_step_deleted",
        **{
            "from": _where(step),
            "addedBy": str(step.added_by) if step.added_by else None,
            "reason": step.add_reason,
        },
    )
    await session.delete(step)
    await session.flush()
    left = [s for s in steps if s.id != step.id]
    _renumber(left)
    await session.flush()
    await _alert_reviewers(session, project, left)  # it may have been the last step that was not done


async def delete_step(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID) -> None:
    """The Admin deletes a step that nothing hangs on (on a published checklist). An engineer deletes only a step he
    added himself that is still untouched."""
    if not await can(session, user, "manage_checklist"):
        await _delete_own_step(session, user, project, step_id)
        return
    await _need_admin(session, user, project)
    steps, index = await _step(session, project, step_id)
    step = steps[index]
    await _require_free(session, await _checklist_of(session, step), [step], "deleted")
    await _remove_step(session, user, project, steps, step)


async def _delete_own_step(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID) -> None:
    await _engineer_write(session, user, project, "add_step", "Your role cannot delete checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=True)
    step = steps[index]
    if step.added_by != user.id:
        raise forbidden("You can only delete a step you added yourself.")
    if step.progress or await _in_use(session, step):
        raise AppError(
            "step_in_use",
            "This step can no longer be deleted: it has been started, or has evidence or comments.",
            status=409,
            reason="You can delete a step you added only while it is untouched.",
        )
    await _remove_step(session, user, project, steps, step)


async def reorder(
    session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID, step_ids: list[uuid.UUID]
) -> None:
    """Sets the order of the steps within each phase of one checklist to the order given; every step of it must be
    listed once. On a published checklist only steps nothing hangs on may change place."""
    await _need_admin(session, user, project)
    owner = await _own_checklist(session, project, checklist_id)
    steps = await checklist_steps(session, owner.id, lock=True)
    if sorted(step_ids) != sorted(s.id for s in steps):
        raise AppError("invalid_order", "List every step of the checklist exactly once.", status=400)
    by_id = {s.id: s for s in steps}
    seen: dict[str, int] = {}
    moved: list[tuple[ChecklistStep, int]] = []
    for step_id in step_ids:
        step = by_id[step_id]
        seen[step.phase] = seen.get(step.phase, 0) + 1
        if step.position != seen[step.phase]:
            moved.append((step, seen[step.phase]))
    await _require_free(session, owner, [step for step, _ in moved], "moved")
    before = {step.id: step.position for step, _ in moved}
    for step, position in moved:
        step.position = position
    if moved:
        await audit.record(
            session,
            actor=user,
            action="checklist_reordered",
            subject_type="project",
            subject_id=str(project.id),
            subject_label=project.number,
            details={
                "checklistId": str(owner.id),
                "moved": [
                    {"stepId": str(s.id), "title": s.title, "phase": s.phase, "from": before[s.id], "to": position}
                    for s, position in moved
                ],
                "actor": audit.actor_details(user),
            },
        )
    await session.flush()


async def reset_step(session: AsyncSession, user: User, project: Project, step_id: uuid.UUID) -> None:
    """Takes a started step back to pending and removes the evidence of this attempt, so the engineer starts it again.
    Only on a published checklist, and never on a finished step: its evidence may have been reviewed, so it is sent
    back (or its approval undone) instead, which keeps everything."""
    await _need_admin(session, user, project)
    steps, index = await _step(session, project, step_id)
    step = steps[index]
    if (await _checklist_of(session, step)).status != "published":
        raise AppError(
            "checklist_draft",
            "A draft checklist has nothing to reset.",
            status=409,
            reason="Reset reopens a step an engineer has worked on. Publish the checklist first.",
        )
    if step.state == COMPLETE:
        raise AppError(
            "step_finished",
            "This step is finished, so it cannot be reset.",
            status=409,
            reason="Send it back instead. If it is approved, undo the approval first. Its evidence is then kept.",
        )
    await _drop_evidence(session, step)
    step.state, step.progress = PENDING, 0  # the saved server name is kept
    # the saved answers are kept, like the server name: the engineer sees them and may change them before finishing
    await _note(session, user, project, step, "checklist_step_reset")
    await session.flush()
    await recalculate(session, steps)


def _renumber(ordered: list[ChecklistStep]) -> None:
    """Positions 1..n inside each phase, for steps already in the order they are done in."""
    seen: dict[str, int] = {}
    for s in ordered:
        seen[s.phase] = seen.get(s.phase, 0) + 1
        s.position = seen[s.phase]


def _slot(rest: list[ChecklistStep], after_id: uuid.UUID | None) -> tuple[int, str]:
    """Where a step goes among `rest` (the other steps of the checklist, in order): the index and the phase it joins.
    It joins the phase of the step it follows; at the very start it is the first installation step. It can never go
    before a completed step, because the order of work already done is fixed."""
    if after_id is None:
        index, phase = 0, "installation"
    else:
        found = next((i for i, s in enumerate(rest) if s.id == after_id), None)
        if found is None:
            raise not_found("The step it should follow does not exist in this checklist.")
        index, phase = found + 1, rest[found].phase
    if any(_passed(s) for s in rest[index:]):
        raise AppError(
            "before_completed_step",
            "A step cannot go before a step that is already complete.",
            status=409,
            reason="Choose a place after the last completed step.",
        )
    return index, phase


def _clean_reason(reason: str) -> str:
    reason = reason.strip()
    if len(reason) < MIN_REASON:
        raise AppError(
            "reason_required",
            f"Give a reason of at least {MIN_REASON} characters for adding this step.",
            status=400,
        )
    return reason


async def add_engineer_step(
    session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID, body: AddedStepIn
) -> ChecklistStep:
    """An assigned engineer adds an extra step to a PUBLISHED checklist of his project, with a mandatory reason. It
    always needs evidence. The server sets who added it and when; the reason cannot be changed afterwards."""
    await _engineer_write(session, user, project, "add_step", "Your role cannot add checklist steps.")
    owner = await _own_checklist(session, project, checklist_id)
    if owner.status != "published":
        raise not_found("That checklist does not exist.")  # engineers never see a draft
    reason = _clean_reason(body.reason)
    title = body.title.strip()
    if not title:
        raise AppError("invalid_title", "Give the step a title.", status=400)
    rest = await checklist_steps(session, owner.id, lock=True)
    index, phase = _slot(rest, body.after_step_id)
    step = ChecklistStep(
        id=uuid.uuid4(),
        project_id=project.id,
        checklist_id=owner.id,
        phase=phase,
        position=0,
        title=title,
        instructions=body.instructions.strip(),
        evidence_required=True,
        added_by=user.id,
        added_at=datetime.now(UTC),
        add_reason=reason,
    )
    session.add(step)
    _renumber([*rest[:index], step, *rest[index:]])
    await session.flush()
    await _note(
        session,
        user,
        project,
        step,
        "checklist_step_added",
        to=_where(step),
        addedBy="engineer",
        reason=reason,
        afterStepId=str(body.after_step_id) if body.after_step_id else None,
    )
    return step


async def move_step(
    session: AsyncSession, user: User, project: Project, step_id: uuid.UUID, after_id: uuid.UUID | None
) -> None:
    """Moves one step to follow another (or to the very start). An engineer moves only steps he added himself that are
    not complete; the Admin moves any step that is not complete (a standard step only while nothing hangs on it).
    Neither can put a step before a completed one."""
    is_admin = await can(session, user, "manage_checklist")
    if is_admin:
        await _need_admin(session, user, project)
    else:
        await _engineer_write(session, user, project, "add_step", "Your role cannot move checklist steps.")
    steps, index = await _step(session, project, step_id, published_only=not is_admin)
    step = steps[index]
    if _passed(step):
        raise AppError("step_complete", "A completed step cannot be moved.", status=409)
    if not is_admin and step.added_by != user.id:
        raise forbidden("You can only move steps you added yourself.")
    if is_admin and step.added_by is None:
        await _require_free(session, await _checklist_of(session, step), [step], "moved")
    if after_id == step.id:
        raise AppError("invalid_position", "A step cannot follow itself.", status=400)
    rest = [s for s in steps if s.id != step.id]
    slot, phase = _slot(rest, after_id)
    before = _where(step)
    step.phase = phase
    _renumber([*rest[:slot], step, *rest[slot:]])
    after = _where(step)
    if after != before:
        await _note(
            session,
            user,
            project,
            step,
            "checklist_step_moved",
            **{"from": before, "to": after, "afterStepId": str(after_id) if after_id else None},
        )
    await session.flush()


async def _module_of(
    session: AsyncSession, project: Project, module_ref: str | None, module_type: str | None
) -> str | None:
    """Checks that the module exists on this project in the record store, and returns its type. The record store holds
    modules as records and not as rows, so this is the only link between a checklist and its module."""
    if module_ref is None:
        return module_type
    record = await session.get(ProjectRecord, ("modules", module_ref[:64]))
    if record is None or record.project_id != project.id or len(module_ref) > 64:
        raise not_found("That module does not exist on this project.")
    recorded = record.data.get("moduleType")
    recorded = recorded if isinstance(recorded, str) and recorded else None
    if module_type is not None and recorded is not None and module_type != recorded:
        raise AppError(
            "module_type_mismatch", "That module is of a different type.", status=400, reason=f"It is a {recorded}."
        )
    return module_type or recorded


Line = tuple[int | None, list[str]]


async def _order_records(
    session: AsyncSession, project_id: uuid.UUID | None = None
) -> dict[uuid.UUID, list[ProjectRecord]]:
    """The documents, lines and modules the frontend saved, by project (every project when none is named)."""
    query = select(ProjectRecord).where(ProjectRecord.store.in_(("documents", "lines", "modules")))
    if project_id is not None:
        query = query.where(ProjectRecord.project_id == project_id)
    out: dict[uuid.UUID, list[ProjectRecord]] = {}
    for record in (await session.execute(query)).scalars():
        out.setdefault(record.project_id, []).append(record)
    return out


_SETUP_TITLE = re.compile(r"setup|installation|configuration|implementation", re.IGNORECASE)


def _support_only(line: dict[str, Any]) -> bool:
    """A line that only carries support (it becomes an entitlement), the same rule as isSupportOnly in the frontend."""
    title = str(line.get("title") or "")
    if not re.search("support", title, re.IGNORECASE):
        return False
    return line.get("supportScope") is True or (
        bool(re.search("support charges", title, re.IGNORECASE)) and not _SETUP_TITLE.search(title)
    )


def _module_lines(
    records: list[ProjectRecord], module_ref: str | None, module_type: str | None, *, setup_only: bool = False
) -> list[Line]:
    """The number and text (description and scope bullets) of the proforma invoice lines that belong to one module, in
    order: its own line and the lines joined to it. Without a `module_ref` they are the lines of that module type.
    Lines of other modules, lines that need no checklist, archived lines, purchase orders and replaced or waiting
    documents are left out, and so are support-only lines (their bullets stay support scope). With `setup_only` the
    product line is left out too, so only the setup and service lines are read."""
    documents: set[str] = set()
    lines: list[tuple[str, dict[str, Any]]] = []
    module: dict[str, Any] = {}
    for record in records:
        data = record.data
        if record.store == "lines":
            lines.append((record.id, data))
        elif record.store == "modules":
            if record.id == module_ref:
                module = data
        elif data.get("type") == "pi" and data.get("active") and not data.get("pendingDuplicate"):
            documents.add(record.id)
    joined = {module.get("productLineId")}
    for key in ("serviceLineIds", "pairedLineIds"):
        ids = module.get(key)
        joined.update(ids if isinstance(ids, list) else [])
    lines.sort(key=lambda ln: (str(ln[1].get("documentOrder") or ""), str(ln[1].get("no") or "").zfill(6)))
    out: list[Line] = []
    for line_id, line in lines:
        if line.get("archived") or str(line.get("documentId")) not in documents or line.get("moduleType") == "none":
            continue
        if _support_only(line):
            continue
        if setup_only and (line_id == module.get("productLineId") if module_ref else line.get("kind") == "product"):
            continue
        if not (line_id in joined if module_ref else module_type and line.get("moduleType") == module_type):
            continue
        scope = line.get("scopeItems")
        parts = [line.get("title"), *(scope if isinstance(scope, list) else [])]
        number = line.get("no")
        out.append((number if isinstance(number, int) else None, [p for p in parts if isinstance(p, str)]))
    return out


def _firewall_titles(records: list[ProjectRecord], module_ref: str | None) -> list[str]:
    """The titles of a firewall module's lines, the main product line first, then the lines joined to it in the order
    the module lists them. Archived lines are left out."""
    module: dict[str, Any] = {}
    lines: dict[str, dict[str, Any]] = {}
    for record in records:
        if record.store == "lines":
            lines[record.id] = record.data
        elif record.store == "modules" and record.id == module_ref:
            module = record.data
    ids: list[Any] = [module.get("productLineId")]
    for key in ("serviceLineIds", "pairedLineIds"):
        joined = module.get(key)
        ids.extend(joined if isinstance(joined, list) else [])
    return [
        str(lines[i].get("title") or "")
        for i in ids
        if isinstance(i, str) and i in lines and not lines[i].get("archived")
    ]


async def _sop_of_module(
    session: AsyncSession, records: list[ProjectRecord], module_ref: str | None, module_type: str | None, work_type: str
) -> ResolvedSop | None:
    """The published SOP for a module. A firewall gets the set of its brand (read from its main line first, then the
    lines joined to it) and never the general set: a brand with no set, or one that cannot be told, gets None."""
    if module_type != firewall_brand.FIREWALL:
        return await resolve(session, module_type, work_type)
    brand = firewall_brand.brand_of(_firewall_titles(records, module_ref)) if module_ref else None
    set_type = firewall_brand.set_type(brand)
    if set_type is None:
        return None
    return await resolve(session, set_type, work_type, general_fallback=False)


def _source(match: draft_options.LineMatch | None) -> DraftOptionSourceOut | None:
    if match is None or match.line is None:
        return None
    return DraftOptionSourceOut(line=match.line, word=match.word, snippet=match.snippet)


async def draft_choices(
    session: AsyncSession,
    user: User,
    project: Project,
    module_ref: str | None,
    module_type: str | None,
    chosen_work_type: str | None,
) -> DraftOptionsOut:
    """What the Generate checklist area starts from: the work type this module's own lines suggest, whether there are
    steps for the work type (the chosen one, else the suggested one), and the choices its published SOP asks about,
    each with whether the PI suggests Yes. Nothing is changed."""
    await require(session, user, "manage_checklist", "Only an Admin can change the checklist.")
    module_ref = module_ref.strip() if module_ref else None
    module_type = await _module_of(session, project, module_ref or None, module_type)
    records = (await _order_records(session, project.id)).get(project.id, [])
    lines = _module_lines(records, module_ref or None, module_type)
    setup_lines = _module_lines(records, module_ref or None, module_type, setup_only=True)
    existing = work_types.existing_setup_matches(lines, module_type)
    suggested = work_types.EXISTING if existing else work_types.NEW
    work_type = chosen_work_type or suggested
    sop = await _sop_of_module(session, records, module_ref or None, module_type, work_type)
    unavailable = (
        "reconfiguration"
        if work_type == work_types.EXISTING and sop is None
        else "brand"
        if module_type == firewall_brand.FIREWALL and sop is None
        else None
    )
    keys = {draft_options.option_of(step.params) for step in sop.steps} if sop else set()
    out: list[DraftOptionOut] = []
    for option in draft_options.OPTIONS:
        if option.key not in keys or not option.applies_to(module_type):
            continue
        matches = option.matches(setup_lines if option.setup_only else lines)
        first = matches[0] if matches else None
        out.append(
            DraftOptionOut(
                key=option.key,
                suggested=first is not None,
                matched=first.word if first else None,
                source=_source(first),
                more=max(len(matches) - 1, 0),
                label=option.label,
            )
        )
    return DraftOptionsOut(
        work_type=work_type,
        # no general fallback crosses work types, so an existing setup never gets the new installation steps
        available=unavailable is None,
        unavailable=unavailable,
        suggestion=WorkTypeSuggestionOut(
            work_type=suggested,
            source=_source(existing[0] if existing else None),
            more=max(len(existing) - 1, 0),
        ),
        options=out,
    )


async def project_work_types(session: AsyncSession) -> dict[uuid.UUID, str | None]:
    """One work type per project (ADR 0012): for each module the type of its checklist, else what its lines suggest.
    A whole-project checklist counts too. Checklists of modules that no longer exist count only when the project has
    no module left. None means nothing is decided. Projects with no module and no checklist are left out."""
    records = await _order_records(session)
    rows = await session.execute(
        select(ProjectChecklist.project_id, ProjectChecklist.module_ref, ProjectChecklist.work_type)
    )
    checklists: dict[uuid.UUID, dict[str | None, str]] = {}
    for project_id, module_ref, work_type in rows.all():
        checklists.setdefault(project_id, {})[module_ref] = work_type
    out: dict[uuid.UUID, str | None] = {}
    for project_id in set(records) | set(checklists):
        own = records.get(project_id, [])
        chosen = checklists.get(project_id, {})
        modules = [r for r in own if r.store == "modules"]
        found = [chosen[None]] if None in chosen else []
        for module in modules:
            kind = chosen.get(module.id)
            if kind is None:
                lines = _module_lines(own, module.id, None)
                found_type = module.data.get("moduleType")
                matches = work_types.existing_setup_matches(lines, found_type if isinstance(found_type, str) else None)
                kind = work_types.EXISTING if matches else work_types.NEW
            found.append(kind)
        out[project_id] = work_types.overall(found if modules else chosen.values())
    return out


async def list_work_types(session: AsyncSession, user: User) -> dict[uuid.UUID, str | None]:
    if not await sees_all_projects(session, user):
        raise forbidden("Only an Admin can see the work type of every project.")
    return await project_work_types(session)


async def generate_checklist(
    session: AsyncSession,
    user: User,
    project: Project,
    module_ref: str | None,
    module_type: str | None,
    work_type: str,
    options: dict[str, bool] | None = None,
) -> tuple[ProjectChecklist, int]:
    """Creates a DRAFT checklist for one module (or the whole project when `module_ref` is empty), as a copy of the
    published SOP: the module's own set if there is one, else the general set for the work type. The copy has new ids
    and every step pending; it keeps the SOP version and step ids for reference only, so later SOP edits never reach
    it (ADR 0007). Steps that depend on an option are copied only when it was chosen; the draft records the choice for
    every option the SOP asks about. A module has one checklist. Returns the checklist and its number of steps."""
    await require(session, user, "manage_checklist", "Only an Admin can change the checklist.")
    # the lock also keeps two requests from both finding no checklist for the module
    await lock_open_project(session, project)
    module_ref = module_ref.strip() if module_ref else None
    module_type = await _module_of(session, project, module_ref or None, module_type)
    same = ProjectChecklist.module_ref == module_ref if module_ref else ProjectChecklist.module_ref.is_(None)
    taken = (
        await session.execute(select(ProjectChecklist.id).where(ProjectChecklist.project_id == project.id, same))
    ).first()
    if taken is not None:
        raise AppError(
            "checklist_exists",
            "This module already has a checklist."
            if module_ref
            else "This project already has a whole-project checklist.",
            status=409,
            reason="A module has one checklist. Discard its draft to start again.",
        )
    records = (await _order_records(session, project.id)).get(project.id, [])
    sop = await _sop_of_module(session, records, module_ref or None, module_type, work_type)
    if sop is None and work_type == work_types.EXISTING:
        raise AppError(
            "reconfiguration_not_available", "Reconfiguration steps for this module are not available yet", status=404
        )
    if sop is None and module_type == firewall_brand.FIREWALL:
        raise AppError(
            "checklist_brand_not_available", "Checklist steps for this brand are not available yet", status=404
        )
    if sop is None or not sop.steps:
        raise AppError("sop_not_found", "No published SOP matches this module and work type.", status=404)
    asked = {draft_options.option_of(step.params) for step in sop.steps}
    chosen = {key: (options or {}).get(key, False) for key in asked if key}
    steps = [step for step in sop.steps if draft_options.included(step.params, chosen)]
    if not steps:
        raise AppError("sop_not_found", "The published SOP has no steps for these choices.", status=404)
    owner = ProjectChecklist(
        id=uuid.uuid4(),
        project_id=project.id,
        module_ref=module_ref or None,
        module_type=module_type,
        work_type=work_type,
        status="draft",
        sop_version_id=sop.version.id,
        options=chosen,
        created_by=user.id,
    )
    session.add(owner)
    await session.flush()
    placed: dict[str, int] = {}  # positions run 1..n inside each phase, with no gap where a step was left out
    for step in steps:
        placed[step.phase] = placed.get(step.phase, 0) + 1
        session.add(
            ChecklistStep(
                id=uuid.uuid4(),
                project_id=project.id,
                checklist_id=owner.id,
                phase=step.phase,
                position=placed[step.phase],
                title=step.title,
                state=PENDING,
                sop_version_id=sop.version.id,
                sop_step_id=step.id,
                evidence_required=step.evidence_required,
                evidence_hint=step.evidence_hint,
                step_key=step.params.get("step_key"),
                path_group=step.params.get("path_group"),
            )
        )
    await session.flush()
    await recalculate(session, await checklist_steps(session, owner.id))
    await audit.record(
        session,
        actor=user,
        action="checklist_generated",
        subject_type="project",
        subject_id=str(project.id),
        subject_label=project.number,
        details={
            "checklistId": str(owner.id),
            "moduleRef": module_ref,
            "sopSet": sop.sop_set.key,
            "sopVersion": sop.version.version,
            "sopVersionId": str(sop.version.id),
            "moduleType": module_type,
            "workType": work_type,
            "options": chosen,
            "steps": len(steps),
            "actor": audit.actor_details(user),
        },
    )
    return owner, len(steps)


async def discard_checklist(session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID) -> None:
    """Deletes a draft checklist with its steps. A published checklist cannot be deleted this way."""
    await _need_admin(session, user, project)
    owner = await _own_checklist(session, project, checklist_id)
    if owner.status != "draft":
        raise AppError(
            "checklist_published",
            "A published checklist cannot be discarded.",
            status=409,
            reason="Only a draft can be discarded.",
        )
    await audit.record(
        session,
        actor=user,
        action="checklist_discarded",
        subject_type="project",
        subject_id=str(project.id),
        subject_label=project.number,
        details={"checklistId": str(owner.id), "moduleRef": owner.module_ref, "actor": audit.actor_details(user)},
    )
    await session.delete(owner)  # its steps go with it (ON DELETE CASCADE)
    await session.flush()


def _label_of(owner: ProjectChecklist, project: Project) -> str:
    """What an alert calls the checklist: the module's type, or the project number for a whole-project checklist."""
    return owner.module_type.replace("_", " ").capitalize() if owner.module_type else project.number


async def current_engineers(session: AsyncSession, project: Project) -> list[uuid.UUID]:
    """The active accounts assigned to the project now, longest on it first: the only engineers it alerts."""
    found = await session.execute(
        select(ProjectAssignment.engineer_id)
        .join(User, User.id == ProjectAssignment.engineer_id)
        .where(
            ProjectAssignment.project_id == project.id,
            ProjectAssignment.removed_at.is_(None),  # still assigned to this project
            User.is_active.is_(True),  # and not deactivated
        )
        .order_by(ProjectAssignment.assigned_at)
    )
    return list(found.scalars())


async def publish_checklist(session: AsyncSession, user: User, project: Project, checklist_id: uuid.UUID) -> int:
    """Makes a draft visible to the engineers and alerts the ones assigned to the project. Refused when it has no
    steps or is already published. Returns the number of engineers alerted."""
    await _need_admin(session, user, project)
    owner = await _own_checklist(session, project, checklist_id)
    if owner.status == "published":
        raise AppError("checklist_published", "This checklist is already published.", status=409)
    count = (
        await session.execute(
            select(func.count()).select_from(ChecklistStep).where(ChecklistStep.checklist_id == owner.id)
        )
    ).scalar_one()
    if not count:
        raise AppError(
            "checklist_empty",
            "This checklist has no steps, so it cannot be published.",
            status=409,
            reason="Add at least one step first.",
        )
    owner.status, owner.published_at, owner.published_by = "published", datetime.now(UTC), user.id
    engineers = await current_engineers(session, project)
    label = _label_of(owner, project)
    for engineer_id in engineers:
        notify(
            session,
            user_id=engineer_id,
            type="checklist_published",
            title="Checklist ready",
            message=f"Checklist for {label} is ready",
            project_id=project.id,
        )
    await audit.record(
        session,
        actor=user,
        action="checklist_published",
        subject_type="project",
        subject_id=str(project.id),
        subject_label=project.number,
        details={
            "checklistId": str(owner.id),
            "moduleRef": owner.module_ref,
            "steps": count,
            "alerted": len(engineers),
            "actor": audit.actor_details(user),
        },
    )
    await session.flush()
    return len(engineers)
