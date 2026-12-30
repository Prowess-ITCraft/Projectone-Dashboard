# 0011. Server reconfiguration: one checklist that adapts to the answers

Date: 2026-12-15
Status: Accepted

## Context

An existing server is not installed from scratch. What has to be done depends on its condition and on the state of its
Active Directory: a format and rebuild, a domain rebuild, or only the group policies. The product owner chose one
checklist that adapts, answered by engineers; the system never reads the server.

## Decision

- **One SOP set**, `server-reconfiguration` (module `server`, work type `existing`), seeded by `scripts/seed_sop.py`.
  The steps it shares with `sop_server_new.json` are written once: a step of the new file says `{"ref": "<title>"}` and
  the seed reads title, phase, hint and params from the server set, adding the path params. The new file pins the
  server set's version (`based_on`); seeding stops with an error when the server set has moved on, so the shared steps
  are reviewed and the reconfiguration set gets a new version in the same change.
- **Answers** are questions in SOP params (`fields`: yes/no, number, text, checkbox). They are saved on the checklist
  step (`checklist_steps.answers`) through `PUT .../steps/{id}/answers`, checked by type on the server, and fixed once
  the step is complete. Only an Admin sending it back reopens a step (ADR 0014); the saved answers stay and may be changed before finishing.
  The audit entry says who, when and which questions, never the answers.
- **The path** is one pure function (`app/domain/reconfiguration.py`) from the answers to, per step, `applies` and
  `blocked_reason`, and for the checklist the recommended start (Format, Domain, Policies only), its reason and the
  badges. The server runs it after every answer and every change of a step's state and stores the two values on the
  steps (`applies`, `blocked_reason`, with `step_key` and `path_group` copied from the SOP at generation).
- **Hidden** (does not apply): not counted, no evidence, never holds up the next step, every write refused (409
  `step_hidden`). **Blocked** (a format is required and the backup and format are not both complete): applies, counts
  as not done, every write refused (409 `step_blocked`). Steps hidden on the path are left out of the step counts of
  the checklist list, My work and the CSV.
- **Format** is required when the server is unstable (step 1) or the manual fix ends with "fixed? no". A Windows kernel
  error only recommends it. The kernel rule is one flag, `recommends_format`, on one checkbox in the SOP data.
- **Ignored errors** are free text; there is no list.
- **Notifications** are unchanged: only currently assigned engineers, and none for the path. The Admin and the engineer
  see badges on the project page and the checklist.

## Consequences

- Other checklists are untouched: a step with no `step_key` and no `path_group` always applies and is never blocked.
- The path groups are written in the SOP data and the rules in `reconfiguration.py`; a new group needs both.
- Steps that depend on an earlier answer appear only once that answer says so; the progress total therefore grows as the
  path becomes known.
