# 0010. Past projects stay open to engineers, view only

Date: 2026-12-07
Status: Accepted

## Context

An engineer used to lose a project completely when they were removed from it, and a handed-over engineer lost it when it was closed or cancelled. The product owner decided an engineer keeps every project they worked on, to look back at, but can never change one they are no longer working on.

## Decision

- An engineer may READ any project they have an assignment row for, current or ended (handed over or removed), whatever its status. A project they were never on is still answered 404, so its existence is not revealed (`services/access.py`).
- A project is `active` for an engineer when they are assigned now AND it is in progress; otherwise it is `past`. `GET /my/projects` returns every project with its real `status` and this `relation`. The frontend lists them under Active projects and Past projects, and shows the status "closed" to engineers as "Completed".
- Writes are unchanged: every engineer write needs a current assignment (403) on a project in progress (409), checked in `checklist._engineer_write`. No write path was added.
- A past engineer reads the whole project: published checklists, steps, comments, evidence in the page, order lines and the lookup sheet. Drafts, documents, customers, evidence download and the CSV export stay out of reach as before.
- The assignment reads give a past engineer the names of the engineers on the project but not their email addresses.
- Alerts are unchanged: only engineers assigned now get them. Old alerts are kept and still open their project, view only.

## Consequences

- A past engineer sees every module of the project, not only the module they worked on: assignments are per project, so there is nothing yet to limit by. Limiting it would need a per-module assignment, or a rule derived from who completed steps and uploaded evidence.
- Every project an engineer was ever on remains in their list; there is no way yet to hide old ones.
