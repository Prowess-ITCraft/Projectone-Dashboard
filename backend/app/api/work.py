"""What an engineer sees of their work: their projects and, inside one, its order lines (read only) and checklist.
These responses are built field by field, so nothing else about a project (documents, coverage, sites, activity,
stages) can reach an engineer through them."""

import uuid
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func, select

from app.api.deps import CurrentUser, SessionDep, SettingsDep
from app.models import ChecklistStep, Customer, Project, ProjectAssignment, ProjectChecklist, ProjectRecord
from app.schemas.common import MyProjectOut, WorkLineOut, WorkOut, WorkProjectOut
from app.services import checklist
from app.services.access import relation, standing, visible_project

router = APIRouter(tags=["work"])
ORDER_DOCUMENT_TYPES = ("pi", "po")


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
    counts: dict[uuid.UUID, tuple[int, int]] = {}
    if found:
        grouped = await session.execute(
            select(
                ChecklistStep.project_id,
                func.count(),
                func.count().filter(ChecklistStep.state == checklist.COMPLETE),
            )
            .join(ProjectChecklist, ProjectChecklist.id == ChecklistStep.checklist_id)
            .where(
                ChecklistStep.project_id.in_([p.id for p, _, _, _ in found]),
                ChecklistStep.applies.is_(True),  # a step hidden on its path is not counted
                ProjectChecklist.status == "published",  # an engineer's counts leave out drafts
            )
            .group_by(ChecklistStep.project_id)
        )
        counts = {pid: (total, done) for pid, total, done in grouped.all()}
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
            step_count=counts.get(p.id, (0, 0))[0],
            steps_done=counts.get(p.id, (0, 0))[1],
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
