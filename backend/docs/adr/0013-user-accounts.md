# 0013. Password rules, temporary passwords, Admin accounts and remembered browsers

Date: 2026-12-28
Status: Accepted. Replaces the shared default engineer password and the seed script's production use in 0005.

## Context

Every engineer started on one shared password, which everyone who was given it knew. An Admin's reset gave no way to see the new password. Anyone could keep a person out by entering five wrong passwords for their email.

## Decision

- **Rules.** `app/domain/password_rules.py`: 10 to 200 characters with an uppercase letter, a lowercase letter, a number and a special character, without the person's name or email (parts of 3 letters or more), and not a common password (a word list that sees through digits, symbols and look-alike characters). The frontend shows the same rules except the common words. Only hashes are stored, so an old password is checked at sign-in; one that breaks a rule must be changed there.
- **Temporary passwords.** A new or reset account gets a random 16 character password, returned once with `Cache-Control: no-store`, valid for 48 hours (`users.temporary_password_expires_at`) and changed at first sign-in. The right password after its time is answered with `temporary_password_expired`; this is the one exception to the single answer for a failed sign-in, and tells a person who is guessing nothing. Owner decision, 28 Dec 2026.
- **The old shared password.** Migration 0015 stops every account that still holds it at once and ends its sessions; other pending accounts get 48 hours. Owner decision, 28 Dec 2026. `DEFAULT_ENGINEER_PASSWORD` is read only by the development seed.
- **Engineers.** `PATCH /users/{id}` changes the name or email of an engineer. A new email ends the sessions and gives a new temporary password. The role is not a field. Both are in the audit log.
- **Admins.** Created and reset only by `scripts/admin_account.py`. A usable Admin is active and has a password they chose. The last one cannot be deactivated; a database lock makes such changes wait for each other, so two requests at once cannot each count on the other's Admin.
- **Remembered browsers.** A successful sign-in sets a second httpOnly cookie, and `remembered_browsers` keeps its SHA-256 for 90 days (`REMEMBERED_BROWSER_DAYS`). Such a browser is held to its own 5 failures instead of the email's; the limit of the address holds for it too. The cookie changes at every sign-in and opens nothing by itself. A reset, a password or email change and a deactivation cancel it.

## Consequences

- After changing a password, a browser is remembered again only from its next sign-in.
- Nobody can recover a temporary password that was not copied; the account is reset again.
- If no Admin can sign in, someone with access to the server runs the command.
