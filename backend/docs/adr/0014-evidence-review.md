# 0014. Evidence review

Date: 2026-12-30
Status: Accepted. Changes reset in ADR 0006 and 0008.

## Context

A completed step was final and nobody checked its evidence. The product owner asked for a review by an Admin that does
not slow the engineer down and never loses what was done before.

## Decision

- **Review status** is apart from the step's state: `waiting`, `approved`, `sent_back`, or none. A step that is
  completed or skipped starts waiting. The next step opens at once. A checklist is approved when every step that
  applies is approved; this is worked out, not stored.
- **Only `review_checklist`** (Admin) decides, and only while the project is in progress. Sending back and undoing an
  approval need a reason. Undoing puts the step back to waiting.
- **Attempts.** Sending back makes the step pending on the next `attempt`. Evidence belongs to an attempt and only the
  current one counts, so new evidence is required. Every decision is a row in `checklist_reviews` with the work it was
  about (who, when, answers, server name, skip reason), and a row in the audit log.
- **Order.** A sent-back step can be redone whatever comes after it, and holds up no later step. One exception: when a
  backup step is sent back, later unfinished steps that erase data (the format step, and steps marked `erases_data` in
  the SOP) are blocked until the backup is done again and approved.
- **Reset** works only on a step that is not finished, so reviewed evidence is never deleted.
- **Two people at once.** Each change locks the project row, and a decision names the attempt on screen. A decision on
  work that has changed since is refused with 409. "Approve all" takes the listed steps, all or none.
- **Alerts**, in the app only: active Admins once per checklist when every step is done (`ready_alerted_at`) and each
  time sent-back work is done again; the engineers assigned now when a step is sent back.
- **Older work.** Migration 0017 puts every finished step up for review and sends no alerts. The waiting list shows
  only projects in progress.

## Consequences

- Run `scripts/seed_sop.py` after the upgrade: it adds the `erases_data` mark to the server reconfiguration set.
- Steps added by hand cannot be recognised as a backup or as erasing data.
- A step added after the "every step is done" alert does not cause a second one.
