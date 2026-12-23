# Delete dummy engineer accounts (development only)

`scripts/delete_dummy_engineers.py` removes the engineer accounts you name from the **local development** database. It refuses any other database, refuses Admins, and changes nothing unless you add `--apply` and type `DELETE`.

All commands are PowerShell, run from the project folder.

## 1. Back the database up first

```powershell
New-Item -ItemType Directory -Force "$HOME\projectone-backups"
docker compose up -d postgres
docker compose exec -T postgres pg_dump -U projectone -d projectone -Fc -f /tmp/before.dump
docker compose cp postgres:/tmp/before.dump "$HOME\projectone-backups\before-delete-engineers.dump"
docker compose exec -T postgres rm /tmp/before.dump
```

**The backup holds customer data and password hashes. It is private: never commit it, never share it, and keep it outside the project folder.** Delete it when you no longer need it.

## 2. See what would happen (dry run)

The API image does not contain the scripts, so the command lends them to a one-off container. Copy each email from the Users page. The `test.com` addresses below are examples.

```powershell
docker compose build api
docker compose run --rm -v "${PWD}/backend/scripts:/app/scripts:ro" api python scripts/delete_dummy_engineers.py `
  --email engineer03@test.com --email engineer04@test.com
```

Repeat `--email` for every account. There is no way to say "all engineers".

## 3. Delete

Run the same command with `--apply` at the end. It prints the summary again and asks you to type `DELETE`.

If it says **PROJECT DATA AFFECTED**, the accounts have evidence, comments, completed or skipped steps, or steps they added. It then refuses unless you also add `--include-project-work`, which:

- deletes their evidence files and comments;
- reopens steps they completed or skipped, and completed steps that lose evidence they need (other people's evidence stays);
- deletes steps they added, or keeps a step as an ordinary one if someone else worked on it.

Later steps that were already complete stay complete. The reopened step has to be done before anything after it that is still open.

## What stays

The activity log is never changed, so it still shows what these accounts did, by name. One entry is added for each deleted account.

## If something went wrong

Stop the app, restore the backup, start again. This replaces everything saved since the backup.

```powershell
docker compose stop api frontend
docker compose cp "$HOME\projectone-backups\before-delete-engineers.dump" postgres:/tmp/before.dump
docker compose exec -T postgres pg_restore -U projectone -d projectone --clean --if-exists /tmp/before.dump
docker compose exec -T postgres rm /tmp/before.dump
docker compose up -d
```
