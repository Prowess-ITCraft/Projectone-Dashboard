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

   and set `DB_PASSWORD` and `DEFAULT_ENGINEER_PASSWORD` as the file describes.

3. `prod up -d --build`

4. Do the first-time setup below, then open `https://127.0.0.1:9443`. The browser warns that it does not know the
   certificate; continue past the warning for a test. To remove the warning, trust it for your Windows account with
   `certutil -user -addstore Root "$HOME\projectone-certs\projectone.crt"`, and remove it again when done
   (`certutil -user -delstore Root 127.0.0.1`). Only trust a certificate whose key you made yourself and keep private.

Stop it with `prod down`. The data stays. **Never add `-v`**: that deletes the database.

## First-time setup

Start empty, **or** restore a backup. Not both.

### Start empty

Create the Admin and the ten engineer accounts. The values are read from your window, not written to a file:

```powershell
$env:ADMIN_EMAIL = Read-Host 'Admin email'
$env:ADMIN_PASSWORD = Read-Host 'Admin password, 10 characters or more'
prod run --rm -e ADMIN_EMAIL -e ADMIN_PASSWORD tools python scripts/seed_accounts.py
Remove-Item Env:ADMIN_EMAIL, Env:ADMIN_PASSWORD
```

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

## Sign-in limits

Failed sign-ins are counted over the last 15 minutes. Once a limit is reached, further sign-ins are refused, the right
password included, until enough of the failures are older than that.

| Limit            | Here                                                 | Development |
| ---------------- | ---------------------------------------------------- | ----------- |
| For each email   | 5, always                                            | 5           |
| For each address | 200, or `LOGIN_MAX_FAILURES_PER_IP` from `.env.prod` | 20          |

The second one is high because the server can see everyone as one address (a VPN, or Docker Desktop on Windows): with a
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
  from one address and share this limit. See "Sign-in limits" below.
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
