import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StrictBool,
    model_serializer,
    model_validator,
)

from app.config import EVIDENCE_CEILING_MB
from app.domain import draft_options, lookup
from app.domain.encoding import MIB, encoded_length


class HealthOut(BaseModel):
    status: str


class VersionOut(BaseModel):
    version: str
    environment: str


class RoleOut(BaseModel):
    key: str
    label: str
    actions: list[str]


class MeOut(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    actions: list[str]
    must_change_password: bool


class SeedOut(BaseModel):
    users: list[str]


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    is_active: bool
    must_change_password: bool
    temporary_password_expires_at: datetime | None
    created_at: datetime
    last_login_at: datetime | None


class NewEngineerIn(BaseModel):
    full_name: str = Field(max_length=120)
    email: str = Field(max_length=254)


class EditEngineerIn(BaseModel):
    """The whole of what can be edited. Anything else, such as a role, is refused rather than ignored."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(max_length=120)
    email: str = Field(max_length=254)


class EditedEngineerOut(BaseModel):
    """`temporary_password` is there only when the email changed, and is shown this once."""

    user: UserOut
    temporary_password: str | None


class UserWithPasswordOut(BaseModel):
    """A new or reset account with its temporary password, shown once to the Admin who asked for it."""

    user: UserOut
    temporary_password: str


class AssignmentOut(BaseModel):
    project_id: uuid.UUID
    engineer_id: uuid.UUID
    full_name: str
    # None for an engineer who may only view the project (past): they get the names, never the addresses
    email: str | None
    assigned_at: datetime


class SetEngineersIn(BaseModel):
    engineer_ids: list[uuid.UUID] = Field(max_length=200)


class ReassignIn(BaseModel):
    """`from` is a Python keyword, so the field has another name and the JSON key is the alias."""

    model_config = ConfigDict(populate_by_name=True)

    from_id: uuid.UUID = Field(alias="from")
    to_id: uuid.UUID = Field(alias="to")


class NotificationOut(BaseModel):
    id: uuid.UUID
    type: str
    title: str
    message: str
    project_id: uuid.UUID | None
    is_read: bool
    created_at: datetime


class NotificationsOut(BaseModel):
    unread_count: int
    items: list[NotificationOut]


class EvidenceOut(BaseModel):
    id: uuid.UUID
    name: str
    media_type: str
    size: int
    uploaded_by_id: uuid.UUID
    uploaded_by_name: str
    uploaded_at: datetime
    can_remove: bool
    slot: str | None = None
    attempt: int = 1


class CommentOut(BaseModel):
    id: uuid.UUID
    body: str
    author_id: uuid.UUID
    author_name: str
    created_at: datetime


class ReviewOut(BaseModel):
    """One decision on a step and the work it was about. `decision` is approved, sent_back or approval_undone;
    `skip_reason` is set when that work was a skip."""

    id: uuid.UUID
    attempt: int
    decision: str
    reason: str | None
    decided_by_name: str
    decided_at: datetime
    submitted_by_name: str | None = None
    submitted_at: datetime | None = None
    skip_reason: str | None = None
    server_name: str | None = None
    answers: dict[str, Any] = {}


class StepLookupOut(BaseModel):
    """Which view of which lookup table a step shows. The table itself is read from the lookups route."""

    table: str
    view: str


class EvidenceSlotOut(BaseModel):
    key: str
    label: str


class StepFieldOut(BaseModel):
    """One question on a step. `type` is yesno, checkbox, number or text."""

    key: str
    type: str
    label: str
    required: bool = False
    required_if: dict[str, Any] | None = None


class StepSettingsOut(BaseModel):
    """What a step asks for beyond the ordinary, read live from the newest published SOP."""

    optional: bool = False
    can_skip: bool = False
    asks_server_name: bool = False
    server_name_suggestion: str = ""
    evidence_slots: list[EvidenceSlotOut] = []
    sub_points: list[str] = []
    fields: list[StepFieldOut] = []


class ChecklistStepOut(BaseModel):
    id: uuid.UUID
    checklist_id: uuid.UUID
    module_ref: str | None
    module_type: str | None
    checklist_status: str
    phase: str
    position: int
    title: str
    evidence_required: bool
    evidence_hint: str
    sop_version_id: uuid.UUID | None
    sop_step_id: uuid.UUID | None
    state: str
    done: bool
    locked: bool
    locked_reason: str | None
    start_date: date | None
    end_date: date | None
    progress: int
    instructions: str = ""
    added_by_id: uuid.UUID | None = None
    added_by_name: str | None = None
    added_at: datetime | None = None
    add_reason: str | None = None
    completed_by_id: uuid.UUID | None = None
    completed_by_name: str | None = None
    completed_at: datetime | None = None
    evidence: list[EvidenceOut]
    comments: list[CommentOut]
    # waiting, approved or sent_back; none until the step is first finished. `attempt` goes up each time it is sent
    # back; `evidence` holds the files of this attempt and `earlier_evidence` those of the ones before
    review_status: str | None = None
    attempt: int = 1
    reviews: list[ReviewOut] = []
    earlier_evidence: list[EvidenceOut] = []
    lookup: StepLookupOut | None = None
    settings: StepSettingsOut | None = None
    server_name: str | None = None
    skipped_by_name: str | None = None
    skipped_at: datetime | None = None
    skip_reason: str | None = None
    # the engineer's answers; `applies` false means the step is hidden on this path (not counted, nothing to do);
    # `blocked_reason` is set while a step cannot be written on yet
    answers: dict[str, Any] = {}
    applies: bool = True
    blocked_reason: str | None = None
    path_group: str | None = None
    step_key: str | None = None


class EvidenceLimitsOut(BaseModel):
    max_bytes: int
    max_files: int
    accepted: list[str]
    accepted_text: str


class PathOut(BaseModel):
    """Where a server reconfiguration checklist stands: what the answers say to do. `severity` is required or
    recommended when a format is needed; `recommended_start` is format, domain or policies (None until known);
    `badges` are format_required, format_recommended and blocked."""

    checklist_id: uuid.UUID
    recommended_start: str | None
    recommended_start_label: str | None
    severity: str | None
    reason: str | None
    badges: list[str]
    blocked_count: int


class ChecklistSummaryOut(BaseModel):
    id: uuid.UUID
    module_ref: str | None
    module_type: str | None
    work_type: str
    status: str
    sop_version_id: uuid.UUID | None
    options: dict[str, bool]
    # the question of each option in `options` that has one (Hyper-V has none)
    option_labels: dict[str, str] = Field(default_factory=dict)
    created_at: datetime
    published_at: datetime | None
    step_count: int
    steps_done: int
    # the review, apart from the engineer's progress; `approved` only when every step is approved
    steps_waiting: int = 0
    steps_approved: int = 0
    steps_sent_back: int = 0
    approved: bool = False
    path: PathOut | None = None
    # where the module stands on the Admin's page; none for a checklist of no current module
    module_position: int | None = None
    # the module's order line, sent only when the project has another module of the same type
    line_title: str | None = None


class ChecklistOut(BaseModel):
    limits: EvidenceLimitsOut
    steps: list[ChecklistStepOut]
    paths: list[PathOut] = []


class StepIn(BaseModel):
    phase: str = Field(pattern="^(installation|configuration)$")
    title: str = Field(min_length=1, max_length=300)
    start_date: date | None = None
    end_date: date | None = None
    progress: int = Field(default=0, ge=0, le=100)


class AddedStepIn(BaseModel):
    """An engineer's extra step. There is no field for who added it, when, or the phase: the server sets them."""

    title: str = Field(min_length=1, max_length=300)
    instructions: str = Field(default="", max_length=2000)
    reason: str = Field(default="", max_length=1000)
    after_step_id: uuid.UUID | None = None  # the step it goes after; empty means the very start


class MoveStepIn(BaseModel):
    after_step_id: uuid.UUID | None = None


class StepPatch(BaseModel):
    instructions: str | None = Field(default=None, max_length=2000)
    phase: str | None = Field(default=None, pattern="^(installation|configuration)$")
    title: str | None = Field(default=None, min_length=1, max_length=300)
    start_date: date | None = None
    end_date: date | None = None
    progress: int | None = Field(default=None, ge=0, le=100)


class DraftOptionsIn(BaseModel):
    """The choices made when generating, by option key (`draft_options.OPTIONS`) to Yes or No. A key that is not in
    that table, or a value that is not true or false, is refused."""

    model_config = ConfigDict(extra="allow")

    hyper_v: StrictBool = False

    @model_validator(mode="after")
    def _known_and_boolean(self) -> "DraftOptionsIn":
        for key, value in (self.model_extra or {}).items():
            if key not in draft_options.OPTION_KEYS:
                raise ValueError(f"Unknown option: {key[:40]}")
            if not isinstance(value, bool):
                raise ValueError(f"The option {key} must be true or false.")
        return self


class DraftOptionSourceOut(BaseModel):
    """The PI line that made a choice suggested: its number, the word found and up to 60 characters around it."""

    line: int
    word: str
    snippet: str


class DraftOptionOut(BaseModel):
    """A choice the published SOP asks for. `matched` is the word in a PI line that made it suggested, `source` is
    the first such line and `more` counts the other lines that match too."""

    key: str
    suggested: bool
    matched: str | None
    source: DraftOptionSourceOut | None = None
    more: int = 0
    # the question shown; Hyper-V has none here, its question is the one the screen has always had
    label: str | None = None

    @model_serializer(mode="wrap")
    def _without_empty_label(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("label") is None:
            data.pop("label", None)
        return data


class WorkTypeSuggestionOut(BaseModel):
    """New installation or existing setup, as the module's own lines suggest it. `source` is the first line that says
    existing and `more` counts the others; with no source the suggestion is a new installation."""

    work_type: str
    source: DraftOptionSourceOut | None = None
    more: int = 0


class DraftOptionsOut(BaseModel):
    """`work_type` is the one `available` and `options` are for: the one asked about, else the suggested one.
    `available` is false when nothing can be generated, and `unavailable` says why: "reconfiguration" (an existing
    setup has no SOP set) or "brand" (a firewall whose brand has no checklist, or cannot be told)."""

    work_type: str
    available: bool
    unavailable: str | None = None
    suggestion: WorkTypeSuggestionOut
    options: list[DraftOptionOut]


class ProjectWorkTypeOut(BaseModel):
    """new, existing or mixed; null when nothing is decided."""

    project_id: uuid.UUID
    work_type: str | None


class GenerateChecklistIn(BaseModel):
    """Which module to draft a checklist for. No `module_ref` means a checklist for the whole project."""

    module_ref: str | None = Field(default=None, max_length=80)
    module_type: str | None = Field(default=None, max_length=80)
    work_type: str = Field(pattern="^(new|existing)$")
    options: DraftOptionsIn = Field(default_factory=DraftOptionsIn)


class GenerateChecklistOut(BaseModel):
    id: uuid.UUID
    status: str
    steps: int


class StepOrderIn(BaseModel):
    step_ids: list[uuid.UUID] = Field(max_length=500)


class EvidenceIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=encoded_length(EVIDENCE_CEILING_MB * MIB))
    slot: str | None = Field(default=None, max_length=40)


class AnswersIn(BaseModel):
    """The answers to save on a step: field key to value. They replace what was saved before; the server checks the
    types against the step's fields."""

    answers: dict[str, Any]


class ServerNameIn(BaseModel):
    name: str = Field(max_length=400)  # the real limit, with its own message, is in the service


class SkipIn(BaseModel):
    reason: str = Field(default="", max_length=1000)


class ReviewStepIn(BaseModel):
    """A step as the Admin saw it. `attempt` is refused when the step has been done again since."""

    step_id: uuid.UUID
    attempt: int = Field(ge=1)


class ApproveIn(BaseModel):
    attempt: int = Field(ge=1)


class DecisionIn(BaseModel):
    """Sending a step back, or undoing an approval: both need a reason."""

    attempt: int = Field(ge=1)
    reason: str = Field(default="", max_length=1000)


class ApproveAllIn(BaseModel):
    """The waiting steps the Admin confirmed. A step that started waiting after that is not in the list, so it is not
    approved unseen."""

    steps: list[ReviewStepIn] = Field(min_length=1, max_length=500)


class WaitingChecklistOut(BaseModel):
    """A checklist with steps waiting for review, on a project in progress."""

    project_id: uuid.UUID
    project_number: str
    customer_name: str
    checklist_id: uuid.UUID
    module_ref: str | None
    module_type: str | None
    line_title: str | None = None
    step_count: int
    steps_done: int
    steps_waiting: int
    steps_approved: int
    waiting_since: datetime | None


class LookupIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=encoded_length(lookup.MAX_BYTES))


class LookupViewOut(BaseModel):
    columns: list[str]
    rows: list[list[str]]


class LookupWarningOut(BaseModel):
    code: str
    message: str


class LookupCountsOut(BaseModel):
    users: int
    departments: int
    locations: int


class LookupTableOut(BaseModel):
    """A parsed lookup sheet. `warnings` is empty for anyone who cannot upload."""

    customer_name: str
    location: str
    counts: LookupCountsOut
    warnings: list[LookupWarningOut]
    views: dict[str, LookupViewOut]


class LookupOut(LookupTableOut):
    version: int
    file_name: str
    uploaded_by_name: str
    uploaded_at: datetime


class CurrentLookupOut(BaseModel):
    lookup: LookupOut | None


class FirewallPolicyViewOut(BaseModel):
    """One view of the firewall policy sheet as a table; `empty` is what to say when it has no rows."""

    columns: list[str]
    rows: list[list[str]]
    empty: str | None = None


class FirewallPolicyTableOut(BaseModel):
    """A parsed firewall policy sheet: the views as tables (what steps show) and the same facts kept apart in
    `details` (summary, policy_groups, vpn). `warnings` is empty for anyone who cannot upload."""

    customer_name: str
    location: str
    counts: LookupCountsOut
    warnings: list[LookupWarningOut]
    views: dict[str, FirewallPolicyViewOut]
    details: dict[str, Any]


class FirewallPolicyOut(FirewallPolicyTableOut):
    version: int
    file_name: str
    uploaded_by_name: str
    uploaded_at: datetime


class CurrentFirewallPolicyOut(BaseModel):
    lookup: FirewallPolicyOut | None


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class WorkLineOut(BaseModel):
    """An order line as an engineer sees it: no money fields, no document, no classification workings."""

    id: str
    number: int | None
    description: str
    quantity: float | int | None
    kind: str | None
    module: str | None
    pairing: str | None


class WorkProjectOut(BaseModel):
    id: uuid.UUID
    number: str
    customer_name: str


class WorkOut(BaseModel):
    project: WorkProjectOut
    lines: list[WorkLineOut]
    limits: EvidenceLimitsOut
    steps: list[ChecklistStepOut]
    paths: list[PathOut] = []


class NextStepOut(BaseModel):
    """The first step an engineer has not finished on a project: its number in its checklist (as the checklist shows
    it), its title and what evidence it asks for."""

    number: int
    title: str
    module_type: str | None = None
    evidence_required: bool = True
    evidence_hint: str = ""


class SentBackStepOut(BaseModel):
    """A step an Admin sent back to the engineers: its number in its checklist, and why."""

    step_id: uuid.UUID
    checklist_id: uuid.UUID
    number: int
    title: str
    module_type: str | None = None
    reason: str
    sent_back_by_name: str
    sent_back_at: datetime


class MyProjectOut(BaseModel):
    id: uuid.UUID
    number: str
    customer_name: str
    assigned_at: datetime
    status: str
    relation: Literal["active", "past"]
    handed_over: bool = False
    handed_over_at: datetime | None = None
    step_count: int
    steps_done: int
    # for the engineer's own start page: when they last did something on the project (finished a step, uploaded
    # evidence, wrote a comment), the work type and modules of its published checklists, and the step to do next
    last_worked_at: datetime | None = None
    work_type: str | None = None
    module_types: list[str] = []
    next_step: NextStepOut | None = None
    # the review of its published checklists; sent-back steps are listed only while the engineer can redo them
    steps_waiting: int = 0
    steps_approved: int = 0
    sent_back: list[SentBackStepOut] = []


class SampleStepsIn(BaseModel):
    project_id: uuid.UUID
    count: int = Field(default=4, ge=1, le=20)


class CounterOut(BaseModel):
    value: int
