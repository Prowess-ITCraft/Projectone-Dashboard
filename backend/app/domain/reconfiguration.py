"""The path through a server reconfiguration checklist: which steps apply, which are blocked, and where to start.
One pure function turns the saved answers into that; the server runs it again on every answer and every change of a
step's state. Nothing here reads a database.

A step takes part when its SOP params give it a `step_key` and a `path_group`. A checklist whose steps have neither
(every other checklist) is never changed by this module: every step applies and none is blocked.

Groups and keys (the questions themselves and the kernel rule are in the SOP data, see step_fields):
  diagnose      condition, event_viewer, sfc, dism, chkdsk, manual_fix   the health check and the repairs
  format        backup, format                                           only when a format is required
  format_only   the OS installation through the last step               only when a format is required
  domain_check  dc_health, dcdiag, remove_ad                             only when no format is required
  ad_rebuild    the AD/DC build and the data steps                       a format, or an AD that could not be repaired
  policies      the group policies step                                  always

A step that depends on an earlier answer applies only when that answer is known and says so. Steps that apply unless
something says otherwise (the health check itself, the domain controller health) apply until then.

Hidden steps (do not apply) are not counted, need no evidence and never hold up the next step. Blocked steps apply and
count as not done, but nothing can be written on them until the format steps are complete.

A step an Admin sent back holds nothing up, with one exception: once the backup was sent back, a later step that erases
data and is not finished stays blocked until the backup has been done again AND approved. A step erases data when it is
the format step, or when its SOP params say `"erases_data": true`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.domain import step_fields

FORMAT, DOMAIN, POLICIES = "format", "domain", "policies"
START_LABELS = {FORMAT: "Format", DOMAIN: "Domain", POLICIES: "Policies only"}
REQUIRED, RECOMMENDED = "required", "recommended"
BADGE_REQUIRED, BADGE_RECOMMENDED, BADGE_BLOCKED = "format_required", "format_recommended", "blocked"

BLOCKED_REASON = "Format required: finish the data backup and the format first."
BLOCKED_GROUPS = ("format_only", "ad_rebuild", "policies")

BACKUP_REASON = "The data backup was sent back. This step opens once the backup is done again and approved."
BACKUP_KEY, FORMAT_KEY = "backup", "format"

REASON_UNSTABLE = "The server is unstable or shows constant critical errors."
REASON_REPAIRS_FAILED = "The repairs did not fix every error."
REASON_KERNEL = "A Windows kernel error is present. You can still run the repairs and continue if they fix everything."
REASON_AD_HEALTHY = "The domain controller shows no errors."
REASON_AD_REPAIRED = "The domain controller errors were resolved."
REASON_AD_BROKEN = "The domain controller errors could not be resolved: remove AD, rebuild it, then do the policies."


@dataclass(frozen=True)
class PathStep:
    """What the rules need to know about one step, in checklist order."""

    key: str | None
    group: str | None
    done: bool
    answers: dict[str, Any]
    fields: list[dict[str, Any]] = field(default_factory=list)
    sent_back: bool = False  # finished once, then sent back: for the order it still counts as done
    unapproved_redo: bool = False  # it was sent back at some time and is not approved (again) yet
    erases_data: bool = False


@dataclass(frozen=True)
class StepVerdict:
    applies: bool
    blocked_reason: str | None


@dataclass(frozen=True)
class PathResult:
    active: bool  # false for a checklist that has no path rules: nothing is hidden or blocked
    verdicts: list[StepVerdict]  # one per step, in the order given
    severity: str | None  # REQUIRED, RECOMMENDED or None
    recommended_start: str | None  # FORMAT, DOMAIN, POLICIES or None while it is not known yet
    reason: str | None
    badges: list[str]
    blocked_count: int


def _applying(step: PathStep) -> bool:
    return step.key is not None or step.group is not None


def evaluate(steps: Sequence[PathStep]) -> PathResult:
    if not any(_applying(s) for s in steps):
        return PathResult(False, [StepVerdict(True, None) for _ in steps], None, None, None, [], 0)
    by_key = {s.key: s for s in steps if s.key}

    def answer(key: str, name: str) -> Any:
        found = by_key.get(key)
        return found.answers.get(name) if found else None

    def number(key: str, name: str) -> int:
        value = answer(key, name)
        return value if isinstance(value, int) and not isinstance(value, bool) else 0

    unstable = answer("condition", "unstable") is True
    applies: dict[str, bool] = {"condition": True, "event_viewer": not unstable}
    found_errors = number("event_viewer", "total_errors") > 0 or number("event_viewer", "critical_errors") > 0
    applies["sfc"] = applies["event_viewer"] and found_errors
    applies["dism"] = applies["sfc"] and answer("sfc", "fixed") is False
    applies["chkdsk"] = applies["dism"] and answer("dism", "fixed") is False
    applies["manual_fix"] = applies["chkdsk"] and answer("chkdsk", "fixed") is False
    format_required = unstable or (applies["manual_fix"] and answer("manual_fix", "fixed") is False)
    applies["dc_health"] = not format_required
    applies["dcdiag"] = applies["dc_health"] and answer("dc_health", "errors_found") is True
    applies["remove_ad"] = applies["dcdiag"] and answer("dcdiag", "resolved") is False
    by_group = {
        "format": format_required,
        "format_only": format_required,
        "domain_check": not format_required,
        "ad_rebuild": format_required or applies["remove_ad"],
        "policies": True,
    }
    format_done = all(s.done or s.sent_back for s in steps if s.key in (BACKUP_KEY, FORMAT_KEY))
    blocked_now = format_required and not format_done

    verdicts: list[StepVerdict] = []
    backup_open = False  # set once a backup that must be approved first has been passed
    for step in steps:
        if step.key is not None and step.key in applies:
            takes_part = applies[step.key]
        elif step.key in ("backup", "format"):
            takes_part = format_required
        elif step.group is not None:
            takes_part = by_group.get(step.group, True)
        else:
            takes_part = True
        blocked = takes_part and blocked_now and step.group in BLOCKED_GROUPS
        erases = step.key == FORMAT_KEY or step.erases_data
        if takes_part and backup_open and erases and not step.done:
            verdicts.append(StepVerdict(True, BACKUP_REASON))
        else:
            verdicts.append(StepVerdict(takes_part, BLOCKED_REASON if blocked else None))
        backup_open = backup_open or (takes_part and step.key == BACKUP_KEY and step.unapproved_redo)

    flagged = any(
        v.applies and step_fields.recommends_format(s.fields, s.answers) for s, v in zip(steps, verdicts, strict=True)
    )
    severity: str | None = REQUIRED if format_required else RECOMMENDED if flagged else None
    start: str | None = None
    reason: str | None = None
    if format_required:
        start = FORMAT
        reason = REASON_UNSTABLE if unstable else REASON_REPAIRS_FAILED
    elif flagged:
        start, reason = FORMAT, REASON_KERNEL
    elif answer("dc_health", "errors_found") is False:
        start, reason = POLICIES, REASON_AD_HEALTHY
    elif answer("dcdiag", "resolved") is True:
        start, reason = POLICIES, REASON_AD_REPAIRED
    elif answer("dcdiag", "resolved") is False:
        start, reason = DOMAIN, REASON_AD_BROKEN
    blocked_count = sum(1 for v in verdicts if v.blocked_reason)
    badges = [
        b for b, on in ((BADGE_REQUIRED, severity == REQUIRED), (BADGE_RECOMMENDED, severity == RECOMMENDED)) if on
    ]
    if blocked_count:
        badges.append(BADGE_BLOCKED)
    return PathResult(True, verdicts, severity, start, reason, badges, blocked_count)
