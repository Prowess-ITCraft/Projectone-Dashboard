# 0008. A checklist per module, drafted by the Admin and published to the engineers

Date: 2026-11-30
Status: Accepted. Extends 0006 (engineer checklist) and 0007 (SOP sets).

## Decision

- **One checklist per module.** A project has one checklist for each component (module) that needs work, plus, if the Admin wants one, a single whole-project checklist. A checklist row (`project_checklists`) names the module by `module_ref`, the module's id in the record store (`project_records`, store `modules`; a text id, not a foreign key, because modules live in the record store), and by `module_type`. `module_ref` NULL means a whole-project checklist. A project has at most one checklist per module, and at most one whole-project checklist.
- **Draft, then published.** A checklist is created as a `draft`. The Admin edits it (add, edit, delete and reorder steps) and publishes it. Publishing records who and when, and cannot be undone.
- **Engineers see only published checklists.** A draft is left out of every list and read for an engineer, and a direct request for one of its steps answers 404, as for a step that does not exist. An engineer cannot act on it. The Admin sees both.
- **Publishing alerts the assigned engineers.** Every engineer actively assigned to the project gets one alert, "Checklist for <module> is ready", through the existing notifications service. Nobody else is alerted.
- **A draft can be discarded.** The Admin can delete a draft checklist with its steps. A published checklist cannot be deleted this way.
- **After publishing, structure is protected.** The Admin may still add steps and edit a step's text. A step can be deleted, or moved, only while it is pending with no evidence and no comments; anything else is refused with a clear message, because engineers' work hangs on it.
- **No one completes a step without evidence.** The Admin's force-complete route is removed (0006 listed it). Evidence stays required on every step that asks for it; the Admin's way to reopen a step is reset, which clears its evidence so the engineer uploads again, and which is refused on a draft. (Since ADR 0014 a finished step is sent back instead, which keeps its evidence.)
- **Strict order applies within one checklist.** The lock chain (installation by position, then configuration by position, each step locked until the one before it is complete) is computed inside each checklist, so one module's steps never wait for another's. Every other rule is unchanged: evidence, states, and "the project must be in progress" for every write, the Admin's included.
- **Steps are copies of the SOP, as in 0007.** Generating a checklist resolves the published SOP for the module type and work type (the module's own set first, then the general set) and copies its steps with new ids. Later SOP edits never reach an existing checklist. The checklist keeps the SOP version id for reference only (`ON DELETE SET NULL`).
- **Migration of existing data.** Every project that already had steps gets one published, whole-project checklist holding them, so nothing disappears from an engineer's screen.
- **Reads stay compatible.** `GET /projects/{id}/checklist` still returns one list of steps, now those of every checklist the caller may see, each step naming its checklist, module and status. `GET /projects/{id}/checklists` lists the checklists.

## Consequences

- The record store's modules are not rows the database can point at. A module that is deleted or recreated in the record store (the browser's reclassification does this) leaves its checklist pointing at an id that no longer exists. The checklist keeps working; it is not removed or re-linked automatically.
- The old single "generate" call, which refused a project that already had any steps, is replaced by creating one checklist at a time.
- Because a published checklist can still gain steps, an installation step added late sits before the configuration steps and so becomes the step they wait for.
