# Running Project One for the people who use it

`docker-compose.prod.yml` serves the production build over HTTPS, runs the API in production mode and keeps its own
database. Its project name is `projectone-prod`, so it shares no container or volume with the development setup.
Development does not change: `docker compose up` still starts the dev server.

|               | Development                                 | This setup                        |
| ------------- | ------------------------------------------- | --------------------------------- |
| Address       | `http://localhost:9555`, this computer only | `https://<address>:9443`          |
| API port      | 9666, this computer only                    | none, only through the web server |
| Database port | 9667, this computer only                    | none                              |
| API document  | `/docs` and `/openapi.json`                 | none                              |
| Reset data    | an Admin, with the development tools        | nobody                            |
| Settings      | in `docker-compose.yml`                     | `.env.prod`                       |

Each container of this setup keeps at most 50 MB of logs (`prod logs`); the oldest are dropped.

Commands below are for PowerShell, run in the repository folder. This shortens them; define it in each new window:

```powershell
function prod { docker compose -f docker-compose.prod.yml --env-file .env.prod @args }
```

## Try it on a laptop

Use `https://127.0.0.1:9443`, **not** `localhost`. A browser keeps cookies per host name, whatever the port: the secure
session cookie of this setup under `localhost` can stop the development app on `localhost:9555` from signing in until
you sign out here.

1. Make a test certificate, outside the repository:

   ```powershell
   New-Item -ItemType Directory -Force "$HOME\projectone-certs"
   docker run --rm -v "$HOME\projectone-certs:/out" alpine/openssl req -x509 -newkey rsa:2048 -nodes -days 365 `
     -keyout /out/projectone.key -out /out/projectone.crt -subj "/CN=127.0.0.1" -addext "subjectAltName=IP:127.0.0.1"
   ```

2. `Copy-Item .env.prod.example .env.prod`, then fill in `.env.prod`:

   ```
   CORS_ORIGINS=https://127.0.0.1:9443
   TLS_CERT_FILE=C:/Users/<you>/projectone-certs/projectone.crt
   TLS_KEY_FILE=C:/Users/<you>/projectone-certs/projectone.key
   ```

   and set `DB_PASSWORD` as the file describes.

3. `prod up -d --build`

4. Do the first-time setup below, then open `https://127.0.0.1:9443`. The browser warns that it does not know the
   certificate; continue past the warning for a test. To remove the warning, trust it for your Windows account with
   `certutil -user -addstore Root "$HOME\projectone-certs\projectone.crt"`, and remove it again when done
   (`certutil -user -delstore Root 127.0.0.1`). Only trust a certificate whose key you made yourself and keep private.

Stop it with `prod down`. The data stays. **Never add `-v`**: that deletes the database.

## First-time setup

Start empty, **or** restore a backup. Not both.

### Start empty

Create the first Admin, as "Admin accounts" below describes. No engineer account is made for you: the Admin adds each
engineer on the Users page.

Load the SOPs (safe to run again; it adds only what is missing):

```powershell
prod run --rm tools python scripts/seed_sop.py
```

### Restore a backup

See below. The backup brings its own accounts and SOPs. A backup of a development database also brings its test
projects; its `@dev.local` accounts cannot sign in here.

## Backups

The database holds everything, uploaded files included. Keep backups **outside the repository** and copy them to
another machine: a backup holds customer data.

```powershell
New-Item -ItemType Directory -Force "$HOME\projectone-backups"
prod exec -T postgres pg_dump -U projectone -Fc -f /tmp/backup.dump projectone
prod cp postgres:/tmp/backup.dump "$HOME\projectone-backups\projectone-$(Get-Date -Format yyyy-MM-dd-HHmm).dump"
prod exec -T postgres rm /tmp/backup.dump
```

(Do not redirect `pg_dump` output with `>` in PowerShell: it damages the file.)

Restoring **replaces everything** in this setup's database, so take a backup first if it holds anything:

```powershell
prod stop web api
prod cp "<backup file>" postgres:/tmp/restore.dump
prod exec -T postgres dropdb -U projectone --force projectone
prod exec -T postgres createdb -U projectone projectone
prod exec -T postgres pg_restore -U projectone -d projectone --no-owner --exit-on-error /tmp/restore.dump
prod exec -T postgres rm /tmp/restore.dump
prod up -d
```

The API brings an older backup up to the current database layout when it starts.

## Updating

Back up, get the new code, then `prod up -d --build`.

The update to temporary passwords (December 2026) also does this, once:

- An engineer who never replaced the shared starting password is signed out and can no longer sign in. Their status is
  "Temporary password expired"; reset them on the Users page.
- Any other account still waiting for its first password change has 48 hours from the update.
- Someone whose own password does not meet the password rules is asked for a new one at their next sign-in.
- `DEFAULT_ENGINEER_PASSWORD` is no longer used. Delete its line from `.env.prod`.

After the update that adds evidence review, also run `seed_sop.py` once, as under "Start empty" above. It marks the step
that erases the disk, so a backup that was sent back can lock it.

## Accounts

### Admin accounts

An Admin is created, or given a new password, only by someone with access to the server:

```powershell
prod run --rm tools python scripts/admin_account.py create --email "name@example.com" --name "Full Name"
prod run --rm tools python scripts/admin_account.py reset --email "name@example.com"
```

The command prints a temporary password once. Send it privately, then clear the window (`Clear-Host`); do not send the
output to a file. It works for 48 hours and must be changed at the first sign-in. A reset signs that Admin out
everywhere.

One Admin is enough to work, but the Users page then shows a warning: if that person cannot sign in, only the command
above helps. The last Admin who can sign in can never be deactivated.

### Engineers

An Admin does all of this on the Users page:

- **Add, or Reset password.** A new random password is shown once, with a button that copies it and the email. It works for
  48 hours and must be changed at the first sign-in. If it is lost or expires, reset again.
- **Edit.** The name can change at any time. A new email signs the engineer out and gives a new temporary password. The
  role cannot be changed.
- **Deactivate.** Signs them out at once; their history is kept.

| Status                     | What it means                                                         |
| -------------------------- | --------------------------------------------------------------------- |
| Active                     | Has a password of their own                                           |
| Temporary password         | Has not signed in and chosen a password yet; the time limit is shown  |
| Temporary password expired | Cannot sign in until it is reset                                      |
| Must change password       | The old password breaks a rule; asked for a new one when they sign in |
| Deactivated                | Cannot sign in                                                        |

### Password rules

At least 10 characters, with an uppercase letter, a lowercase letter, a number and a special character. It must not contain
the person's name or email, or be a common password.

## Sign-in limits

Failed sign-ins are counted over the last 15 minutes. Once a limit is reached, further sign-ins are refused, the right
password included, until enough of the failures are older than that.

| Limit            | Here                                                 | Development |
| ---------------- | ---------------------------------------------------- | ----------- |
| For each email   | 5, always                                            | 5           |
| For each browser | 5, for a browser that has signed in before           | 5           |
| For each address | 200, or `LOGIN_MAX_FAILURES_PER_IP` from `.env.prod` | 20          |

A browser in which a person has signed in before is remembered for 90 days. Other people's wrong passwords for that email
do not keep it out: it has its own limit instead. It is forgotten when the password is reset or changed, the email is
changed or the account is deactivated, and remembered again from the next sign-in.

The limit for each address holds for every browser. It is high because the server can see everyone as one address (a VPN, or Docker Desktop on Windows): with a
low limit, the mistakes of a few people would keep everyone out. Where the server sees each person's own address, as with
Docker Engine on Linux and no VPN, 20 is enough. It must be 1 or more. After changing it, run `prod up -d`.

A flood of sign-ins is also slowed by the web server: 100 at once from one address, then 5 a second. An office signing in
together does not reach that.

## Size limits and page security

The web server refuses large requests, and takes a large one only from someone who is signed in. The limits are in
`frontend/nginx/projectone.conf`:

| What                               | Largest file | Largest request |
| ---------------------------------- | ------------ | --------------- |
| Document (PDF, Word, lookup table) | 25 MB        | 36 MB           |
| Checklist evidence                 | 10 MB        | 14 MB           |
| Lookup or firewall policy sheet    | 5 MB         | 7 MB            |
| Everything else                    | none         | 256 KB          |

A request is larger than its file because files are sent as text. To change a file limit, change the API's limit and the
web server's together; a backend test checks that they fit.

The same file sets the Content-Security-Policy: scripts, styles and data only from this address, and no script written
inside a page. Something added from another address (a font, a map, a script) does not load until it is allowed there.

## Before using it on the office server

- **The sign-in limit for each address.** Behind a VPN, or with Docker Desktop (Windows or Mac), everyone can reach the app
  from one address and share this limit. See "Sign-in limits" above.
- **A certificate people's devices trust**, for the name they type: from the company's certificate authority or a public
  one. A self-made certificate means installing it on every PC and phone. Note when it expires; after replacing the
  files run `prod restart web`.
- `CORS_ORIGINS` is that exact address, with the port.
- New passwords in `.env.prod`, not the ones from a laptop trial. Only the people who run the server can read the file.
- The firewall allows the HTTPS port only, from the office network. Do not put it on the internet without a review.
- No other proxy in front. If one is added, the address the web server forwards must be changed with it.
- Docker starts when the server boots (the containers restart by themselves after that). Reboot once and check.
- A daily backup is scheduled, copied off the server, and **a restore has been tried**.
- `https://<address>:9443/api/version` answers `production`.
- Sign in, upload a proforma invoice PDF, attach a photo from a phone, and open and download a file.
