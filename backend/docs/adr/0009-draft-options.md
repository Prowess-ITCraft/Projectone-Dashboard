# 0009. Options chosen when a checklist draft is generated

Date: 2026-12-04
Status: Accepted

## Context

Some server steps apply only when the customer needs Hyper-V. The product owner decided the Admin says Yes or No when generating the draft, and has the last word.

## Decision

- A SOP step may carry `params.when = {"option": "hyper_v"}`. It is copied into a draft only when that option was chosen Yes; a step without `when` is always copied. SOP version 4 of the server set uses this, and where such steps sit is decided by their place in `scripts/data/sop_server_new.json`.
- The choice is stored in `project_checklists.options` (migration 0012) and in the `checklist_generated` audit entry. A set that asks nothing stores nothing.
- To change the choice the Admin discards the draft and generates again.
- `GET /projects/{id}/checklists/draft-options` says what to ask. It suggests Yes when a line of an active proforma invoice (description or scope bullets) has the whole word VM or VMs, or Hyper-V. Purchase orders are not read. The suggestion is never applied by the server: generating without the option means No.

## Consequences

- The suggestion reads order lines as the frontend saves them in the record store, so a change to that record shape must be reflected in `services/checklist.py`.
- Discarding a draft also discards the Admin's hand edits to it.
