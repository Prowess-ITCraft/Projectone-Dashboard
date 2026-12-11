# 0009. Options chosen when a checklist draft is generated

Date: 2026-12-04
Status: Accepted

## Context

Some server steps apply only when the customer needs Hyper-V. The product owner decided the Admin says Yes or No when generating the draft, and has the last word.

## Decision

- A SOP step may carry `params.when = {"option": "hyper_v"}`. It is copied into a draft only when that option was chosen Yes; a step without `when` is always copied. SOP version 4 of the server set uses this, and where such steps sit is decided by their place in `scripts/data/sop_server_new.json`.
- The choice is stored in `project_checklists.options` (migration 0012) and in the `checklist_generated` audit entry. A set that asks nothing stores nothing.
- To change the choice the Admin discards the draft and generates again.
- `GET /projects/{id}/checklists/draft-options` says what to ask. It suggests Yes when a line of the module, on an active proforma invoice, has the whole word VM or VMs, or Hyper-V, in its description or scope bullets. The lines of a module are its own line and the services and licences joined to it; lines of other modules (such as a hosted disaster recovery service that mentions a VM server) and lines that need no checklist are not read. The answer names the first matching line, quotes up to 60 characters of it and counts the others. Purchase orders are not read. The suggestion is never applied by the server: generating without the option means No.

## Consequences

- The suggestion reads modules and order lines as the frontend saves them in the record store, so a change to those record shapes must be reflected in `services/checklist.py`.
- Discarding a draft also discards the Admin's hand edits to it.
