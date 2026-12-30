"""A project's checklist. Every route first finds the project among those the user may see (404 otherwise), then the
service checks the permission (403). An engineer has three actions here: complete a step, add or remove evidence on a
step that awaits it, and comment. Everything that changes the structure or content of a checklist needs
`manage_checklist`, and deciding on finished steps needs `review_checklist`; only an Admin has them."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import CurrentUser, SessionDep, SettingsDep
from app.errors import AppError
from app.models import StoredFile
from app.schemas.common import (
    AddedStepIn,
    AnswersIn,
    ApproveAllIn,
    ApproveIn,
    ChecklistOut,
    ChecklistSummaryOut,
    CommentIn,
    DecisionIn,
    DraftOptionsOut,
    EvidenceIn,
    GenerateChecklistIn,
    GenerateChecklistOut,
    MoveStepIn,
    ProjectWorkTypeOut,
    ServerNameIn,
    SkipIn,
    StepIn,
    StepOrderIn,
    StepPatch,
    WaitingChecklistOut,
)
from app.services import checklist, review
from app.services.access import visible_project

router = APIRouter(prefix="/projects/{project_id}/checklist", tags=["checklist"])

# one work type per project, for the Projects list and the headers
work_types = APIRouter(tags=["checklist"])


@work_types.get("/work-types", response_model=list[ProjectWorkTypeOut])
async def list_work_types(user: CurrentUser, session: SessionDep) -> list[ProjectWorkTypeOut]:
    """New, existing or mixed for every project, from its checklists and otherwise its PI lines. Admin only."""
    found = await checklist.list_work_types(session, user)
    return [ProjectWorkTypeOut(project_id=project, work_type=kind) for project, kind in found.items()]


# what waits for an Admin, across projects
reviews = APIRouter(prefix="/reviews", tags=["checklist"])


@reviews.get("/waiting", response_model=list[WaitingChecklistOut])
async def waiting_checklists(user: CurrentUser, session: SessionDep) -> list[WaitingChecklistOut]:
    """The checklists with steps waiting for review, longest waiting first, on projects in progress. Admin only."""
    return await review.waiting_checklists(session, user)


# a project's checklists (one per module)
checklists = APIRouter(prefix="/projects/{project_id}/checklists", tags=["checklist"])


@checklists.get("", response_model=list[ChecklistSummaryOut])
async def list_checklists(project_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> list[ChecklistSummaryOut]:
    """The project's checklists: an Admin sees drafts and published ones, an engineer only published ones."""
    return await checklist.list_checklists(session, user, await visible_project(session, user, project_id))


@checklists.get("/draft-options", response_model=DraftOptionsOut)
async def draft_choices(
    project_id: uuid.UUID,
    user: CurrentUser,
    session: SessionDep,
    work_type: Annotated[str | None, Query(pattern="^(new|existing)$")] = None,
    module_ref: Annotated[str | None, Query(max_length=80)] = None,
    module_type: Annotated[str | None, Query(max_length=80)] = None,
) -> DraftOptionsOut:
    """What the Admin is asked before generating a checklist, with the suggestions from the PI. Without a
    `work_type` the answer is for the suggested one."""
    project = await visible_project(session, user, project_id)
    return await checklist.draft_choices(session, user, project, module_ref, module_type, work_type)


@checklists.post("", status_code=201, response_model=GenerateChecklistOut)
async def generate(
    project_id: uuid.UUID, body: GenerateChecklistIn, user: CurrentUser, session: SessionDep
) -> GenerateChecklistOut:
    project = await visible_project(session, user, project_id)
    made, count = await checklist.generate_checklist(
        session, user, project, body.module_ref, body.module_type, body.work_type, body.options.model_dump()
    )
    return GenerateChecklistOut(id=made.id, status=made.status, steps=count)


@checklists.post("/{checklist_id}/steps", status_code=201)
async def create_step(
    project_id: uuid.UUID, checklist_id: uuid.UUID, body: StepIn, user: CurrentUser, session: SessionDep
) -> dict[str, str]:
    project = await visible_project(session, user, project_id)
    step = await checklist.create_step(session, user, project, checklist_id, body)
    return {"id": str(step.id)}


@checklists.post("/{checklist_id}/added-steps", status_code=201)
async def add_engineer_step(
    project_id: uuid.UUID, checklist_id: uuid.UUID, body: AddedStepIn, user: CurrentUser, session: SessionDep
) -> dict[str, str]:
    """An assigned engineer adds an extra step, with a reason, to a published checklist."""
    project = await visible_project(session, user, project_id)
    step = await checklist.add_engineer_step(session, user, project, checklist_id, body)
    return {"id": str(step.id)}


@checklists.put("/{checklist_id}/order", status_code=204)
async def reorder(
    project_id: uuid.UUID, checklist_id: uuid.UUID, body: StepOrderIn, user: CurrentUser, session: SessionDep
) -> Response:
    project = await visible_project(session, user, project_id)
    await checklist.reorder(session, user, project, checklist_id, body.step_ids)
    return Response(status_code=204)


@checklists.post("/{checklist_id}/publish", status_code=204)
async def publish(project_id: uuid.UUID, checklist_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Makes a draft visible to engineers and alerts the ones assigned to the project."""
    await checklist.publish_checklist(session, user, await visible_project(session, user, project_id), checklist_id)
    return Response(status_code=204)


@checklists.post("/{checklist_id}/approve-all", status_code=204)
async def approve_all(
    project_id: uuid.UUID, checklist_id: uuid.UUID, body: ApproveAllIn, user: CurrentUser, session: SessionDep
) -> Response:
    """Approves the listed waiting steps of one checklist together, or none when one has changed since."""
    project = await visible_project(session, user, project_id)
    await review.approve_all(session, user, project, checklist_id, body.steps)
    return Response(status_code=204)


@checklists.delete("/{checklist_id}", status_code=204)
async def discard(project_id: uuid.UUID, checklist_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    """Discards a draft checklist. A published one is refused."""
    await checklist.discard_checklist(session, user, await visible_project(session, user, project_id), checklist_id)
    return Response(status_code=204)


VIEWABLE = ("image/jpeg", "image/png", "application/pdf")
EXTENSION_OF = {"image/jpeg": "jpg", "image/png": "png", "image/heic": "heic", "application/pdf": "pdf"}


@router.get("", response_model=ChecklistOut)
async def get_checklist(
    project_id: uuid.UUID, user: CurrentUser, session: SessionDep, settings: SettingsDep
) -> ChecklistOut:
    project = await visible_project(session, user, project_id)
    return await checklist.load(session, user, project, settings)


@router.get("/export.csv")
async def export(project_id: uuid.UUID, user: CurrentUser, session: SessionDep, settings: SettingsDep) -> Response:
    project = await visible_project(session, user, project_id)
    text = await checklist.export_csv(session, user, project, settings)
    filename = project.number.replace("/", "-")
    return Response(
        content=text,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}-checklist.csv"'},
    )


def _evidence_response(file: StoredFile, disposition: str) -> Response:
    extension = EXTENSION_OF.get(file.media_type, "bin")
    return Response(
        content=file.content,
        media_type=file.media_type,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Content-Disposition": f'{disposition}; filename="evidence.{extension}"',
        },
    )


@router.get("/evidence/{evidence_id}/content")
async def evidence_content(
    project_id: uuid.UUID, evidence_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Admin only, for saving a file: shown in the page where a browser can, downloaded otherwise (HEIC)."""
    project = await visible_project(session, user, project_id)
    file = await checklist.evidence_download(session, user, project, evidence_id)
    # browsers cannot show HEIC, so it downloads
    return _evidence_response(file, "attachment" if file.media_type == "image/heic" else "inline")


@router.get("/evidence/{evidence_id}/view")
async def evidence_view(
    project_id: uuid.UUID, evidence_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    """Opens an image or a PDF in the page without saving it: always `inline`, with the file's own content type. HEIC
    uploads are stored as JPEG; a file stored as HEIC before that cannot be shown by a browser, so it is refused here
    and only an Admin can get it, from `/content`."""
    project = await visible_project(session, user, project_id)
    file = await checklist.evidence_file(session, user, project, evidence_id)
    if file.media_type not in VIEWABLE:
        raise AppError(
            "not_viewable",
            "This file cannot be shown in the page.",
            status=415,
            reason="Browsers cannot display HEIC files.",
        )
    return _evidence_response(file, "inline")


# the engineer's actions


@router.post("/steps/{step_id}/complete", status_code=204)
async def complete_step(project_id: uuid.UUID, step_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    await checklist.complete(session, user, await visible_project(session, user, project_id), step_id)
    return Response(status_code=204)


@router.put("/steps/{step_id}/server-name", status_code=204)
async def save_server_name(
    project_id: uuid.UUID, step_id: uuid.UUID, body: ServerNameIn, user: CurrentUser, session: SessionDep
) -> Response:
    project = await visible_project(session, user, project_id)
    await checklist.save_server_name(session, user, project, step_id, body.name)
    return Response(status_code=204)


@router.put("/steps/{step_id}/answers", status_code=204)
async def save_answers(
    project_id: uuid.UUID, step_id: uuid.UUID, body: AnswersIn, user: CurrentUser, session: SessionDep
) -> Response:
    """An assigned engineer saves the answers to a step's questions; the server checks them and works out the path."""
    project = await visible_project(session, user, project_id)
    await checklist.save_answers(session, user, project, step_id, body.answers)
    return Response(status_code=204)


@router.post("/steps/{step_id}/skip", status_code=204)
async def skip_step(
    project_id: uuid.UUID, step_id: uuid.UUID, body: SkipIn, user: CurrentUser, session: SessionDep
) -> Response:
    """An assigned engineer skips an optional step that has not been started, with a reason."""
    await checklist.skip(session, user, await visible_project(session, user, project_id), step_id, body.reason)
    return Response(status_code=204)


@router.post("/steps/{step_id}/untick", status_code=204)
async def untick_step(project_id: uuid.UUID, step_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    await checklist.untick(session, user, await visible_project(session, user, project_id), step_id)
    return Response(status_code=204)


@router.post("/steps/{step_id}/evidence", status_code=204)
async def add_evidence(
    project_id: uuid.UUID,
    step_id: uuid.UUID,
    body: EvidenceIn,
    user: CurrentUser,
    session: SessionDep,
    settings: SettingsDep,
) -> Response:
    project = await visible_project(session, user, project_id)
    await checklist.add_evidence(session, user, settings, project, step_id, body.name, body.content, body.slot)
    return Response(status_code=204)


@router.delete("/steps/{step_id}/evidence/{evidence_id}", status_code=204)
async def remove_evidence(
    project_id: uuid.UUID, step_id: uuid.UUID, evidence_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> Response:
    project = await visible_project(session, user, project_id)
    await checklist.remove_evidence(session, user, project, step_id, evidence_id)
    return Response(status_code=204)


@router.post("/steps/{step_id}/comments", status_code=204)
async def add_comment(
    project_id: uuid.UUID, step_id: uuid.UUID, body: CommentIn, user: CurrentUser, session: SessionDep
) -> Response:
    await checklist.add_comment(session, user, await visible_project(session, user, project_id), step_id, body.body)
    return Response(status_code=204)


# Admin only


@router.patch("/steps/{step_id}", status_code=204)
async def update_step(
    project_id: uuid.UUID, step_id: uuid.UUID, body: StepPatch, user: CurrentUser, session: SessionDep
) -> Response:
    await checklist.update_step(session, user, await visible_project(session, user, project_id), step_id, body)
    return Response(status_code=204)


@router.delete("/steps/{step_id}", status_code=204)
async def delete_step(project_id: uuid.UUID, step_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    await checklist.delete_step(session, user, await visible_project(session, user, project_id), step_id)
    return Response(status_code=204)


@router.put("/steps/{step_id}/position", status_code=204)
async def move_step(
    project_id: uuid.UUID, step_id: uuid.UUID, body: MoveStepIn, user: CurrentUser, session: SessionDep
) -> Response:
    """Moves a step to follow another. An engineer may move only steps he added himself that are not complete."""
    project = await visible_project(session, user, project_id)
    await checklist.move_step(session, user, project, step_id, body.after_step_id)
    return Response(status_code=204)


@router.post("/steps/{step_id}/reset", status_code=204)
async def reset_step(project_id: uuid.UUID, step_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> Response:
    await checklist.reset_step(session, user, await visible_project(session, user, project_id), step_id)
    return Response(status_code=204)


# the review of finished steps


@router.post("/steps/{step_id}/approve", status_code=204)
async def approve_step(
    project_id: uuid.UUID, step_id: uuid.UUID, body: ApproveIn, user: CurrentUser, session: SessionDep
) -> Response:
    await review.approve(session, user, await visible_project(session, user, project_id), step_id, body.attempt)
    return Response(status_code=204)


@router.post("/steps/{step_id}/reject", status_code=204)
async def reject_step(
    project_id: uuid.UUID, step_id: uuid.UUID, body: DecisionIn, user: CurrentUser, session: SessionDep
) -> Response:
    """Sends a waiting step back to the engineers, with a reason. Nothing of it is deleted."""
    project = await visible_project(session, user, project_id)
    await review.send_back(session, user, project, step_id, body.attempt, body.reason)
    return Response(status_code=204)


@router.post("/steps/{step_id}/undo-approval", status_code=204)
async def undo_approval(
    project_id: uuid.UUID, step_id: uuid.UUID, body: DecisionIn, user: CurrentUser, session: SessionDep
) -> Response:
    """Takes an approval back, with a reason. The step waits for review again."""
    project = await visible_project(session, user, project_id)
    await review.undo_approval(session, user, project, step_id, body.attempt, body.reason)
    return Response(status_code=204)
