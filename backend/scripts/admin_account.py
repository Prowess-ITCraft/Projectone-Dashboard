"""Creates an Admin, or gives one a new password. This is the only way to do either: it needs access to the server.

    python scripts/admin_account.py create --email name@example.com --name "Full Name"
    python scripts/admin_account.py reset --email name@example.com

The temporary password is printed once and stored nowhere. It works for 48 hours and must be changed at the first
sign-in. A reset signs the Admin out everywhere. Both are recorded in the audit log.

Run it in the backend folder, or in the production setup as frontend/docs/production.md describes. The database is
DATABASE_URL, from the environment or backend/.env.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app.config import get_settings  # noqa: E402
from app.db import create_database  # noqa: E402
from app.errors import AppError  # noqa: E402
from app.services.accounts import create_admin, reset_admin, usable_admins  # noqa: E402


def arguments(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create an Admin, or give one a new temporary password.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create an Admin")
    create.add_argument("--email", required=True)
    create.add_argument("--name", required=True)
    reset = commands.add_parser("reset", help="give an Admin a new temporary password")
    reset.add_argument("--email", required=True)
    return parser.parse_args(argv)


async def run(database_url: str, args: argparse.Namespace) -> list[str]:
    """The lines to print. They are built only after the change is saved, so a password shown is one that works."""
    database = create_database(database_url)
    try:
        async with database.sessions() as session, session.begin():
            if args.command == "create":
                user, password = await create_admin(session, full_name=args.name, email=args.email)
            else:
                user, password = await reset_admin(session, email=args.email)
            others = await usable_admins(session, without=user.id)
    finally:
        await database.engine.dispose()
    lines = [
        f"{'Created the Admin' if args.command == 'create' else 'New password for the Admin'} {user.email}",
        f"Temporary password: {password}",
        "It is shown only now, works for 48 hours and must be changed at the first sign-in.",
    ]
    if not others:
        lines.append("Warning: no other Admin can sign in. Consider creating a second one.")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    args = arguments(argv)
    try:
        lines = asyncio.run(run(get_settings().database_url, args))
    except AppError as error:
        print(error.message, file=sys.stderr)
        return 2
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
