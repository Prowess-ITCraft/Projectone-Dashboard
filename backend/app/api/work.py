"""What an engineer sees of their work: their projects and, inside one, its order lines (read only) and checklist.
These responses are built field by field, so nothing else about a project (documents, coverage, sites, activity,
stages) can reach an engineer through them."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, SessionDep, SettingsDep
from app.domain import work_type as work_types
from app.models import (
    ChecklistComment,
    ChecklistEvidence,
    ChecklistStep,
    Customer,
    Project,
    ProjectAssignment,
    ProjectChecklist,
    ProjectRecord,
)
from app.schemas.common import MyProjectOut, NextStepOut, SentBackStepOut, WorkLineOut, WorkOut, WorkProjectOut
from app.services import checklist, review
from app.services.access import ACTIVE, relation, standing, visible_project

router = APIRouter(tags=["work"])
ORDER_DOCUMENT_TYPES = ("pi", "po")


async def _start_page_facts(
    session: Any, user: Any, project_ids: list[uuid.UUID]
) -> tuple[
    dict[uuid.UUID, datetime],
    dict[uuid.UUID, tuple[str | None, list[str]]],
    dict[uuid.UUID, NextStepOut],
    dict[uuid.UUID, list[SentBackStepOut]],
]:
    """What the start page adds to each project, from the same published checklists the counts come from: when the
    user last worked on it, its work type and modules, the step to do next, and the steps sent back. One query each,
    for all projects."""
    mine = (
        select(ChecklistStep.project_id, func.max(ChecklistStep.completed_at)).where(
            ChecklistStep.completed_by == user.id
        ),
        select(ChecklistStep.project_id, func.max(ChecklistEvidence.uploaded_at))
        .join(ChecklistEvidence, ChecklistEvidence.step_id == ChecklistStep.id)
        .where(ChecklistEvidence.uploaded_by == user.id),
        select(ChecklistStep.project_id, func.max(ChecklistComment.created_at))
        .join(ChecklistComment, ChecklistComment.step_id == ChecklistStep.id)
        .where(ChecklistComment.author_id == user.id),
    )
    last: dict[uuid.UUID, datetime] = {}
    for query in mine:
        grouped = await session.execute(
            query.where(ChecklistStep.project_id.in_(project_ids)).group_by(ChecklistStep.project_id)
        )
        for pid, at in grouped.all():
            if at is not None and (pid not in last or at > last[pid]):
                last[pid] = at

    owners = (
        await session.execute(
            select(ProjectChecklist)
            .where(ProjectChecklist.project_id.in_(project_ids), ProjectChecklist.status == "published")
            .order_by(ProjectChecklist.created_at, ProjectChecklist.id)
        )
    ).scalars()
    by_project: dict[uuid.UUID, list[ProjectChecklist]] = {}
    for owner in owners:
        by_project.setdefault(owner.project_id, []).append(owner)
    steps = (
        (
            await session.execute(
                select(ChecklistStep).where(
                    ChecklistStep.checklist_id.in_([o.id for group in by_project.values() for o in group]),
                    ChecklistStep.applies.is_(True),  # a hidden step is not shown to the engineer, so it has no number
                )
            )
        ).scalars()
        if by_project
        else []
    )
    steps_of: dict[uuid.UUID, list[ChecklistStep]] = {}
    for step in steps:
        steps_of.setdefault(step.checklist_id, []).append(step)

    kinds: dict[uuid.UUID, tuple[str | None, list[str]]] = {}
    upcoming: dict[uuid.UUID, NextStepOut] = {}
    numbered: list[tuple[ProjectChecklist, int, ChecklistStep]] = []
    for pid, group in by_project.items():
        kinds[pid] = (
            work_types.overall(o.work_type for o in group),
            list(dict.fromkeys(o.module_type for o in group if o.module_type)),
        )
        for owner in group:
            ordered = sorted(steps_of.get(owner.id, []), key=lambda s: (checklist.PHASES.index(s.phase), s.position))
            numbered += [(owner, number, step) for number, step in enumerate(ordered, start=1)]
            for number, step in enumerate(ordered, start=1):
                if pid not in upcoming and step.state != checklist.COMPLETE:
                    upcoming[pid] = NextStepOut(
                        number=number,
                        title=step.title,
                        module_type=owner.module_type,
                        evidence_required=step.evidence_required,
                        evidence_hint=step.evidence_hint,
                    )
                    break
    return last, kinds, upcoming, await review.sent_back_steps(session, numbered)


@router.get("/my/projects", response_model=list[MyProjectOut])
async def my_projects(user: CurrentUser, session: SessionDep) -> list[MyProjectOut]:
    """Every project the user has ever been assigned to, newest assignment first. `relation` is `active` while they
    are assigned now and the project is in progress, else `past` (view only): handed over, removed, or the project is
    on hold, closed or cancelled. `status` is the project's real status. `handed_over` marks a project whose latest
    assignment of theirs ended in a handover."""
    where = await standing(session, user)
    handed = where.handed_over
    wanted = where.ever
    rows = await session.execute(
        select(Project, Customer.name, func.max(ProjectAssignment.assigned_at), func.max(ProjectAssignment.removed_at))
        .join(ProjectAssignment, ProjectAssignment.project_id == Project.id)
        .join(Customer, Customer.id == Project.customer_id)
        .where(ProjectAssignment.engineer_id == user.id, Project.id.in_(wanted))
        .group_by(Project.id, Customer.name)
        .order_by(func.max(ProjectAssignment.assigned_at).desc())
    )
    found = rows.all()
    counts: dict[uuid.UUID, tuple[int, int, int, int]] = {}
    if found:
        grouped = await session.execute(
            select(
                ChecklistStep.project_id,
                func.count(),
                func.count().filter(ChecklistStep.state == checklist.COMPLETE),
                func.count().filter(ChecklistStep.review_status == checklist.WAITING),
                func.count().filter(ChecklistStep.review_status == checklist.APPROVED),
            )
            .join(ProjectChecklist, ProjectChecklist.id == ChecklistStep.checklist_id)
            .where(
                ChecklistStep.project_id.in_([p.id for p, _, _, _ in found]),
                ChecklistStep.applies.is_(True),  # a step hidden on its path is not counted
                ProjectChecklist.status == "published",  # an engineer's counts leave out drafts
            )
            .group_by(ChecklistStep.project_id)
        )
        counts = {pid: (total, done, waiting, approved) for pid, total, done, waiting, approved in grouped.all()}
    last, kinds, upcoming, sent_back = (
        await _start_page_facts(session, user, [p.id for p, _, _, _ in found]) if found else ({}, {}, {}, {})
    )
    none = (0, 0, 0, 0)
    return [
        MyProjectOut(
            id=p.id,
            number=p.number,
            customer_name=name,
            assigned_at=at,
            status=p.status,
            relation=relation(p, where.active),
            handed_over=p.id in handed,
            handed_over_at=ended if p.id in handed else None,
            step_count=counts.get(p.id, none)[0],
            steps_done=counts.get(p.id, none)[1],
            last_worked_at=last.get(p.id),
            work_type=kinds.get(p.id, (None, []))[0],
            module_types=kinds.get(p.id, (None, []))[1],
            next_step=upcoming.get(p.id),
            steps_waiting=counts.get(p.id, none)[2],
            steps_approved=counts.get(p.id, none)[3],
            # on a past project there is nothing to redo
            sent_back=sent_back.get(p.id, []) if relation(p, where.active) == ACTIVE else [],
        )
        for p, name, at, ended in found
    ]


def work_lines(documents: list[dict[str, Any]], lines: list[dict[str, Any]]) -> list[WorkLineOut]:
    """The order lines of the active order documents, with only the fields an engineer needs."""
    active = {
        d.get("id")
        for d in documents
        if d.get("active") and not d.get("pendingDuplicate") and d.get("type") in ORDER_DOCUMENT_TYPES
    }
    shown = sorted(
        (ln for ln in lines if not ln.get("archived") and ln.get("documentId") in active),
        key=lambda ln: (ln.get("documentOrder") or 0, ln.get("no") or 0),
    )
    number_of = {ln.get("id"): ln.get("no") for ln in shown}
    out: list[WorkLineOut] = []
    for ln in shown:
        paired = number_of.get(ln.get("pairedToLineId"))
        out.append(
            WorkLineOut(
                id=str(ln.get("id")),
                number=ln.get("no"),
                description=str(ln.get("title") or ""),
                quantity=ln.get("qty"),
                kind=ln.get("kind"),
                module=ln.get("moduleType"),
                pairing=f"Line {paired}" if paired else None,
            )
        )
    return out


@router.get("/projects/{project_id}/work", response_model=WorkOut)
async def project_work(project_id: uuid.UUID, user: CurrentUser, session: SessionDep, settings: SettingsDep) -> WorkOut:
    project = await visible_project(session, user, project_id)
    customer = await session.get(Customer, project.customer_id)
    records = (
        await session.execute(
            select(ProjectRecord).where(
                ProjectRecord.project_id == project.id, ProjectRecord.store.in_(("documents", "lines"))
            )
        )
    ).scalars()
    by_store: dict[str, list[dict[str, Any]]] = {"documents": [], "lines": []}
    for r in records:
        by_store[r.store].append(r.data)
    data = await checklist.load(session, user, project, settings)
    return WorkOut(
        project=WorkProjectOut(id=project.id, number=project.number, customer_name=customer.name if customer else ""),
        lines=work_lines(by_store["documents"], by_store["lines"]),
        limits=data.limits,
        steps=data.steps,
        paths=data.paths,
    )
