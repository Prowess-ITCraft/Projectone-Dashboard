"""Creates the accounts a development database starts with: one Admin, Engineer 01 and Engineer 02. It refuses to run
with any other ENVIRONMENT: there, create the Admin with scripts/admin_account.py, and the Admin adds each engineer on
the Users page.

Run from the backend folder after `alembic upgrade head`:

    ADMIN_EMAIL=... ADMIN_PASSWORD=... DEFAULT_ENGINEER_PASSWORD=... .venv/Scripts/python scripts/seed_accounts.py

Settings (from the environment or backend/.env):
- DATABASE_URL                the database to seed
- ADMIN_EMAIL                 the Admin's email (required)
- ADMIN_PASSWORD              the Admin's first password (required; never in the repository)
- DEFAULT_ENGINEER_PASSWORD   the starting password of both engineers (required; never in the repository, and only its
                              hash goes into the database)
- ADMIN_NAME                  the Admin's name (default "Admin")
- ENGINEER_EMAIL_DOMAIN       domain for engineer01@... and engineer02@... (default: the domain of ADMIN_EMAIL)

Both passwords must meet the password rules (app/domain/password_rules.py), and every account must choose a new one at
first sign-in. Running the script again creates only what is missing and never changes an existing password.
"""

import asyncio
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.db import create_database  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.services.accounts import (  # noqa: E402
    Seeded,
    seed_accounts,
)


def load_env(path: Path) -> None:
    """Reads KEY=VALUE lines from a local .env into the environment, without overriding what is already set."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


async def seed(database_url: str) -> list[Seeded]:
    if not get_settings().is_development:
        raise AppError(
            "development_only",
            "This script is for development only. Create the Admin with scripts/admin_account.py; the Admin adds the "
            "engineers on the Users page.",
        )
    database = create_database(database_url)
    try:
        async with database.sessions() as session, session.begin():
            return await seed_accounts(
                session,
                admin_email=os.environ.get("ADMIN_EMAIL", ""),
                admin_password=os.environ.get("ADMIN_PASSWORD", ""),
                admin_name=os.environ.get("ADMIN_NAME", "Admin"),
                engineer_domain=os.environ.get("ENGINEER_EMAIL_DOMAIN") or None,
                default_password=os.environ.get("DEFAULT_ENGINEER_PASSWORD", ""),
            )
    finally:
        await database.engine.dispose()


def main() -> int:
    load_env(BACKEND / ".env")
    missing = [k for k in ("ADMIN_EMAIL", "ADMIN_PASSWORD", "DEFAULT_ENGINEER_PASSWORD") if not os.environ.get(k)]
    if missing and get_settings().is_development:
        print(f"Set {', '.join(missing)} (in the environment or backend/.env) and run again.", file=sys.stderr)
        return 2
    try:
        results = asyncio.run(seed(os.environ.get("DATABASE_URL") or get_settings().database_url))
    except AppError as error:
        print(error.message, file=sys.stderr)
        return 2

    for s in results:
        print(f"{'created' if s.created else 'exists '}  {s.role:<8}  {s.email}")
    made = sum(1 for s in results if s.created and s.role == "engineer")
    print()
    print(f"{made} engineer accounts created. Every new account must choose its own password at first sign-in.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
