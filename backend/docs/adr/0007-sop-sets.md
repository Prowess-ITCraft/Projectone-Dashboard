# 0007. SOP step sets: a checklist is a copy of a published SOP

Date: 2026-11-27
Status: Accepted for what is built in this branch. The two evidence checks below are planned and not built.

## Decision

- **Where they live.** SOP sets, their versions and their steps are rows in PostgreSQL (`sop_sets`, `sop_versions`, `sop_steps`). No step list is written in application code. The first set is data, loaded by `scripts/seed_sop.py`.
- **A set** has a unique key, a name, a `work_type` (`new` or `existing`) and an optional `module_type`. `module_type` NULL is the general set for that work type.
- **Versions.** A version is a `draft` (editable) or `published` (read only). The newest published version of a set is the one used. Steps are added, edited, reordered and deleted in a draft only.
- **Choosing a set.** For a module type and work type, the published set for exactly that pair is used if there is one; otherwise the published general set (module type NULL) for that work type.
- **A project's checklist is a copy.** `generate_checklist` copies the resolved published steps into the project's `checklist_steps` with new ids, state `pending`, and the SOP version and step ids kept for reference. Editing or publishing a SOP afterwards never changes a project that already has its checklist. A project that already has steps is refused. Manual steps keep both SOP ids empty.
- **Progress and evidence attach to step ids, never positions.** Positions only order the steps.
- **Evidence is required by default for every step.** Each step has `evidence_required` (default true), an `evidence_hint` (what the evidence should show) and `params` (JSONB for configuration values later, driven by lookup tables). `evidence_required` and `evidence_hint` are copied onto the project's step. A step with `evidence_required` false can be completed without a file; every other rule (strict order, locks, states) is unchanged.
- **Evidence is never deleted automatically.** No timer, no cleanup job. Only an Admin deletes it, by hand. That action is not built in this branch.
- **Permission.** A new action `manage_sop` (create, edit and publish SOP sets and read them) belongs to Admin only. Engineers get nothing new. Generating a checklist needs `manage_checklist`, which is also Admin only.
- **Layers.** `services/sop.py` knows nothing about evidence or checklist state. The only link from the checklist to SOPs is `checklist.generate_checklist`, which uses `sop.resolve` and nothing else from the SOP service.

## Planned, not built in this branch: two evidence checks

**Check 1, at upload, judges quality only.** Is the image clear and usable? An unclear image is refused with a reason; the engineer uploads again and moves on. It does not judge whether the content is right.

**Check 2, once, when every step is done and before the sign-off report.** Each step's evidence is verified against its step and its configuration. Each step gets a verification status: not checked, verified, failed (with a reason) or needs Admin. This is separate from the step's done state.

- A failed step shows red with the reason and the step's `evidence_hint`. The engineer replaces the evidence on that step only; later steps stay as they are.
- A needs-Admin step shows that. The Admin approves it or sends it back, and the decision is audited with a note.
- The check starts automatically when the last step is done. A Check again button runs it after fixes.
- The sign-off report is generated only when every step is verified.
- The checker sits behind one interface so the model can be swapped. Which model is used is still open.

## Consequences

- Editing a SOP is safe at any time: only new projects see it.
- A project can never be regenerated from a newer SOP in this branch. If that is needed, it is a later, explicit Admin action.
- Check 2 will need a verification status per project step and a place for the Admin's decision and note; those columns and tables are added when it is built, not now.
