"""The server reconfiguration set and its rules, without a database: the file is built from the server set by
reference and cannot drift from it unnoticed, the answers are checked by type, and every path through the checklist
comes out as agreed. Titles of the real steps are used, with invented answers."""

import copy
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

from app.domain import reconfiguration as rules
from app.domain import step_fields
from tests.conftest import BACKEND

DATA = Path(BACKEND) / "scripts" / "data"
OS_STEP = "OS installation on the C drive"
LAST_STEPS = [
    "Network teaming",
    "EPS installation",
    "EPS definitions update",
    "Windows authentication and activation",
    "Restart server",
    "Data transfer (server ready)",
]
POLICIES_STEP = "Group policies creation: fine-tune user policies"


def seed_module() -> Any:
    spec = importlib.util.spec_from_file_location("seed_sop", DATA.parent / "seed_sop.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "sop_server_new.json").read_text(encoding="utf-8"))
    return data


def reconfiguration_file() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((DATA / "sop_server_reconfiguration.json").read_text(encoding="utf-8"))
    return data


def resolved() -> dict[str, Any]:
    data: dict[str, Any] = seed_module().resolve_definition(reconfiguration_file())
    return data


# the file is the server set plus the new steps, and cannot drift from it


def test_every_shared_step_is_the_server_sets_own_step() -> None:
    original = {s["title"]: s for s in source()["steps"]}
    shared = [s for s in resolved()["steps"] if s["title"] in original]
    assert len(shared) == sum(1 for s in reconfiguration_file()["steps"] if "ref" in s)
    for step in shared:
        old = original[step["title"]]
        assert step["phase"] == old["phase"] and step.get("evidence_hint") == old.get("evidence_hint")
        extra = {"path_group", "step_key", "erases_data"}
        assert {k: v for k, v in step["params"].items() if k not in extra} == old.get("params", {})
        assert step["params"]["path_group"]
    # the shared steps keep the order they have in the server set
    order = [s["title"] for s in source()["steps"]]
    assert [s["title"] for s in shared] == [t for t in order if t in {s["title"] for s in shared}]


def test_no_step_before_the_os_installation_is_in_the_set() -> None:
    titles = [s["title"] for s in source()["steps"]]
    before = titles[: titles.index(OS_STEP)]
    assert len(before) == 8
    assert not set(before) & {s["title"] for s in resolved()["steps"]}


def test_the_path_groups_cover_the_steps_as_agreed() -> None:
    steps = resolved()["steps"]
    number = {s["title"]: i for i, s in enumerate(source()["steps"], start=1)}
    group = {number[s["title"]]: s["params"]["path_group"] for s in steps if s["title"] in number}
    assert {n: g for n, g in group.items() if g == "ad_rebuild"}.keys() == {14, 15, 16, 18, 19, *range(20, 30)}
    assert group[30] == "policies"
    assert {9, 10, 11, 12, 13, 17, *range(31, 42)} == {n for n, g in group.items() if g == "format_only"}
    assert [s["title"] for s in steps][-6:] == LAST_STEPS


def test_the_set_is_pinned_to_the_version_of_the_server_set_it_was_written_against(tmp_path: Path) -> None:
    assert reconfiguration_file()["based_on"]["version"] == source()["version"]
    # a newer server set stops the seeding until the shared steps are reviewed and this set gets a new version
    moved = copy.deepcopy(source()) | {"version": source()["version"] + 1}
    (tmp_path / "sop_server_new.json").write_text(json.dumps(moved), encoding="utf-8")
    with pytest.raises(ValueError, match="Review the shared steps"):
        seed_module().resolve_definition(reconfiguration_file(), tmp_path)
    # a step the server set no longer has stops it too
    renamed = copy.deepcopy(source())
    renamed["steps"][8]["title"] = "OS installation, renamed"
    (tmp_path / "sop_server_new.json").write_text(json.dumps(renamed), encoding="utf-8")
    with pytest.raises(ValueError, match="does not have"):
        seed_module().resolve_definition(reconfiguration_file(), tmp_path)


def test_every_new_step_needs_evidence_and_a_path_key() -> None:
    new = [s for s in resolved()["steps"] if s["title"] not in {x["title"] for x in source()["steps"]}]
    assert len(new) == 11
    assert all(s["evidence_required"] is True and s["params"]["step_key"] for s in new)
    # the kernel rule is written once, on the Event Viewer step
    flagged = [
        (s["title"], f["key"])
        for s in resolved()["steps"]
        for f in step_fields.fields_of(s.get("params", {}))
        if f["recommends_format"]
    ]
    assert flagged == [("Event Viewer: Windows logs", "kernel_error")]


# answers


def test_answers_are_checked_by_type() -> None:
    fields = step_fields.fields_of(
        next(s for s in resolved()["steps"] if s["title"] == "Event Viewer: Windows logs")["params"]
    )
    ok, problem = step_fields.clean(
        fields, {"total_errors": 12, "critical_errors": 0, "kernel_error": True, "ignored_errors": " x "}
    )
    assert problem is None and ok == {
        "total_errors": 12,
        "critical_errors": 0,
        "kernel_error": True,
        "ignored_errors": "x",
    }
    for bad in (
        {"total_errors": "12"},
        {"total_errors": -1},
        {"total_errors": True},
        {"total_errors": 1.5},
        {"kernel_error": "yes"},
        {"ignored_errors": 5},
        {"ignored_errors": "x" * 2001},
        {"unknown": 1},
        {"ignored_errors": "a\x00b"},
    ):
        assert step_fields.clean(fields, bad)[1], bad
    assert step_fields.clean(fields, {"ignored_errors": "  ", "total_errors": None}) == ({}, None)  # unanswered
    assert step_fields.missing(fields, {}) == ["Total errors", "Critical errors"]


def test_a_text_can_be_required_only_while_another_answer_says_so() -> None:
    fields = step_fields.fields_of(
        next(s for s in resolved()["steps"] if s["title"].startswith("Server condition"))["params"]
    )
    assert step_fields.missing(fields, {"unstable": False}) == []
    assert step_fields.missing(fields, {"unstable": True}) == ["What you see"]
    assert step_fields.missing(fields, {}) == [
        "Is the server unstable, with constant critical errors or visible issues?"
    ]


# the path


class Run:
    """The real steps of the set, with invented answers, in order."""

    def __init__(self, hyper_v: bool = False) -> None:
        self.steps = [
            s
            for s in resolved()["steps"]
            if hyper_v or (s.get("params", {}).get("when") or {}).get("option") != "hyper_v"
        ]
        self.answers: dict[str, dict[str, Any]] = {}
        self.done: set[str] = set()

    def set(self, key: str, **answers: Any) -> "Run":
        self.answers[key] = answers
        return self

    def finish(self, *keys: str) -> "Run":
        self.done.update(keys)
        return self

    def result(self) -> rules.PathResult:
        out = []
        for s in self.steps:
            p = s.get("params", {})
            key = p.get("step_key")
            out.append(
                rules.PathStep(
                    key,
                    p.get("path_group"),
                    (key or s["title"]) in self.done,
                    self.answers.get(key or "", {}),
                    step_fields.fields_of(p),
                )
            )
        return rules.evaluate(out)

    def shown(self) -> list[str]:
        verdicts = self.result().verdicts
        return [s["title"] for s, v in zip(self.steps, verdicts, strict=True) if v.applies]

    def blocked(self) -> list[str]:
        verdicts = self.result().verdicts
        return [s["title"] for s, v in zip(self.steps, verdicts, strict=True) if v.blocked_reason]


def number(title_prefix: str) -> int:
    return next(i for i, s in enumerate(source()["steps"], start=1) if s["title"].startswith(title_prefix))


def test_a_checklist_without_path_rules_is_left_alone() -> None:
    result = rules.evaluate([rules.PathStep(None, None, False, {}), rules.PathStep(None, None, True, {})])
    assert not result.active and all(v.applies and not v.blocked_reason for v in result.verdicts)
    assert (result.severity, result.recommended_start, result.badges) == (None, None, [])


def test_before_any_answer_only_the_health_check_and_the_domain_check_and_the_policies_apply() -> None:
    run = Run()
    assert run.shown() == [
        "Server condition: is it unstable, with constant critical errors or visible issues?",
        "Event Viewer: Windows logs",
        "Domain controller health in Event Viewer",
        POLICIES_STEP,
    ]
    assert run.result().recommended_start is None and run.result().badges == []


def test_an_unstable_server_needs_a_format_and_blocks_what_follows_until_it_is_done() -> None:
    run = Run(hyper_v=True).set("condition", unstable=True, what_you_see="x")
    result = run.result()
    assert (result.severity, result.recommended_start, result.reason) == ("required", "format", rules.REASON_UNSTABLE)
    assert result.badges == ["format_required", "blocked"]
    shown = run.shown()
    # no repairs, no domain controller check; the format steps, then the whole server checklist from the OS install
    assert shown[:4] == [shown[0], "Data backup before format", "Format (C drive) done", OS_STEP]
    assert shown[-6:] == LAST_STEPS and POLICIES_STEP in shown and "Remove Active Directory" not in shown
    assert not any(t.startswith(("Event Viewer", "System file", "DISM", "Check Disk", "Manual fix")) for t in shown)
    assert "Server Manager: install the Hyper-V role" in shown  # Hyper-V as chosen
    assert OS_STEP in run.blocked() and POLICIES_STEP in run.blocked() and LAST_STEPS[-1] in run.blocked()
    assert "Data backup before format" not in run.blocked()
    run.finish("backup")
    assert OS_STEP in run.blocked()  # the backup alone is not enough
    run.finish("format")
    assert run.blocked() == [] and run.result().badges == ["format_required"]


def test_the_repairs_run_in_order_and_each_stops_the_chain_when_it_fixes_everything() -> None:
    run = (
        Run()
        .set("condition", unstable=False)
        .set("event_viewer", total_errors=0, critical_errors=0, kernel_error=False)
    )
    assert "System file check: sfc /scannow" not in run.shown()  # no errors, no repairs
    run.set("event_viewer", total_errors=7, critical_errors=0, kernel_error=False)
    assert "System file check: sfc /scannow" in run.shown() and "DISM online repair" not in run.shown()
    run.set("sfc", fixed=True)
    assert "DISM online repair" not in run.shown()
    run.set("sfc", fixed=False)
    assert "DISM online repair" in run.shown() and "Check Disk" not in run.shown()
    run.set("dism", fixed=False)
    assert "Check Disk" in run.shown() and "Manual fix of the remaining errors" not in run.shown()
    run.set("chkdsk", fixed=False)
    assert "Manual fix of the remaining errors" in run.shown()
    assert run.result().severity is None  # not decided until the manual fix is answered
    run.set("manual_fix", fixed=False)
    assert (run.result().severity, run.result().reason) == ("required", rules.REASON_REPAIRS_FAILED)
    run.set("manual_fix", fixed=True)
    assert run.result().severity is None and "Data backup before format" not in run.shown()
    run.set("event_viewer", total_errors=0, critical_errors=3, kernel_error=False)
    assert "System file check: sfc /scannow" in run.shown()  # a critical error alone counts


def test_a_kernel_error_only_recommends_a_format() -> None:
    run = (
        Run().set("condition", unstable=False).set("event_viewer", total_errors=9, critical_errors=2, kernel_error=True)
    )
    run.set("sfc", fixed=True)
    result = run.result()
    assert (result.severity, result.recommended_start, result.reason) == ("recommended", "format", rules.REASON_KERNEL)
    assert result.badges == ["format_recommended"] and run.blocked() == []
    assert "Domain controller health in Event Viewer" in run.shown() and "Data backup before format" not in run.shown()
    # the recommendation goes away with the answer that caused it
    run.set("event_viewer", total_errors=9, critical_errors=2, kernel_error=False)
    assert run.result().severity is None
    # a kernel error on a step that is hidden does not count
    run.set("event_viewer", total_errors=9, critical_errors=2, kernel_error=True).set("condition", unstable=True)
    assert run.result().severity == "required"


def test_the_domain_path_without_and_with_an_ad_rebuild() -> None:
    run = (
        Run()
        .set("condition", unstable=False)
        .set("event_viewer", total_errors=0, critical_errors=0, kernel_error=False)
    )
    run.set("dc_health", errors_found=False)
    result = run.result()
    assert (result.recommended_start, result.reason) == ("policies", rules.REASON_AD_HEALTHY)
    assert run.shown()[-1] == POLICIES_STEP and "DCDIAG" not in run.shown() and OS_STEP not in run.shown()
    assert not set(LAST_STEPS) & set(run.shown())

    run.set("dc_health", errors_found=True).set("dcdiag", errors="x", resolution="y", resolved=True)
    assert (run.result().recommended_start, run.result().reason) == ("policies", rules.REASON_AD_REPAIRED)
    assert "DCDIAG" in run.shown() and "Remove Active Directory" not in run.shown()
    assert "Promote to AD/DC" not in run.shown()

    run.set("dcdiag", errors="x", resolution="", resolved=False)
    assert (run.result().recommended_start, run.result().reason) == ("domain", rules.REASON_AD_BROKEN)
    shown = run.shown()
    ad = [f"{n}" for n in (14, 15, 16, 18, 19, *range(20, 30))]
    titles = [s["title"] for s in source()["steps"]]
    assert all(titles[int(n) - 1] in shown for n in ad) and shown[-1] == POLICIES_STEP
    assert titles[16] not in shown and titles[30] not in shown  # no Hyper-V on this path
    assert OS_STEP not in shown and not set(LAST_STEPS) & set(shown)
    assert shown.index("Remove Active Directory") < shown.index(titles[13])
    assert run.blocked() == [] and run.result().badges == []


def test_blocked_and_hidden_steps_are_told_apart() -> None:
    run = Run().set("condition", unstable=True)
    verdicts = dict(zip((s["title"] for s in run.steps), run.result().verdicts, strict=True))
    assert verdicts["DCDIAG"] == rules.StepVerdict(False, None)  # hidden: nothing to show
    assert verdicts[POLICIES_STEP] == rules.StepVerdict(True, rules.BLOCKED_REASON)  # blocked: shown with its reason
    assert run.result().blocked_count == len(run.blocked())
