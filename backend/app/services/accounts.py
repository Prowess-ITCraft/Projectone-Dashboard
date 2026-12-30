"""Admin accounts, and the accounts a development database starts with.

An Admin is created, or given a new password, only by scripts/admin_account.py, run on the server. The development seed
(scripts/seed_accounts.py) makes one Admin and two engineers with the shared starting password
DEFAULT_ENGINEER_PASSWORD. Running it again creates nothing that already exists and never changes an existing account's
password. Every account made here must choose a new password at first sign-in.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.password_rules import password_problem
from app.domain.role_matrix import ADMIN_ROLE, ENGINEER_ROLE
from app.errors import AppError
from app.models import User
from app.services import audit
from app.services.auth import (
    give_temporary_password,
    hash_password,
    is_valid_email,
    lock_account,
    normalise_email,
)

DEV_ENGINEER_COUNT = 2  # a development database needs only Engineer 01 and 02


NAME_MAX = 120
ADMIN_LOCK = 7103  # the database lock held by whatever could leave no usable Admin
BY_COMMAND = "Command on the server"


async def one_admin_change_at_a_time(session: AsyncSession) -> None:
    """Held until the transaction ends, so two changes to Admin accounts cannot each count on the other's Admin. Taken
    before any account is locked, so two changes never wait for each other in a circle."""
    await session.execute(select(func.pg_advisory_xact_lock(ADMIN_LOCK)))


async def usable_admins(session: AsyncSession, *, without: uuid.UUID | None = None) -> int:
    """How many Admins can sign in and work: active, with a password they chose. One who only holds a temporary
    password does not count, because it may expire unused."""
    query = select(func.count()).where(
        User.role == ADMIN_ROLE,
        User.is_active.is_(True),
        User.password_hash.is_not(None),
        User.temporary_password_expires_at.is_(None),
    )
    if without:
        query = query.where(User.id != without)
    return int((await session.execute(query)).scalar_one())


async def create_admin(session: AsyncSession, *, full_name: str, email: str) -> tuple[User, str]:
    """A new Admin with a temporary password, returned this once."""
    name, address = " ".join(full_name.split()), normalise_email(email)
    if not name or len(name) > NAME_MAX:
        raise AppError("invalid_name", "Give the Admin's full name.")
    if not is_valid_email(address):
        raise AppError("invalid_email", "Give a valid email address.")
    if (await session.execute(select(User).where(User.email == address))).scalar_one_or_none():
        raise AppError("email_taken", "An account with this email already exists. Nothing was changed.", status=409)
    user = User(full_name=name, email=address, role=ADMIN_ROLE)
    session.add(user)
    await session.flush()
    password = await give_temporary_password(session, user)
    await _record(session, user, "admin_created")
    return user, password


async def reset_admin(session: AsyncSession, *, email: str) -> tuple[User, str]:
    """A new temporary password for an Admin, returned this once. Their sessions end."""
    await one_admin_change_at_a_time(session)
    query = select(User).where(User.email == normalise_email(email), User.role == ADMIN_ROLE)
    user = (await session.execute(query)).scalar_one_or_none()
    if user is None:
        raise AppError("not_found", "No Admin has this email. Nothing was changed.", status=404)
    await lock_account(session, user)
    if not user.is_active:
        raise AppError(
            "account_deactivated",
            "This Admin is deactivated. Another Admin can reactivate them on the Users page. Nothing was changed.",
            status=409,
        )
    password = await give_temporary_password(session, user)
    await _record(session, user, "password_reset")
    return user, password


async def _record(session: AsyncSession, user: User, action: str) -> None:
    await audit.record(
        session,
        actor=None,
        action=action,
        subject_type="user",
        subject_id=str(user.id),
        subject_label=user.full_name,
        reason=BY_COMMAND,
    )


@dataclass
class Seeded:
    full_name: str
    email: str
    role: str
    created: bool


def engineer_email(n: int, domain: str) -> str:
    return f"engineer{n:02d}@{domain}"


async def _ensure(session: AsyncSession, *, full_name: str, email: str, role: str, password: str) -> Seeded:
    found = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if found is not None:
        return Seeded(found.full_name, found.email, found.role, created=False)
    user = User(
        full_name=full_name,
        email=email,
        password_hash=await hash_password(password),
        role=role,
        must_change_password=True,
    )
    session.add(user)
    await session.flush()
    await audit.record(
        session, actor=None, action="user_seeded", subject_type="user", subject_id=str(user.id), subject_label=full_name
    )
    return Seeded(full_name, email, role, created=True)


async def seed_accounts(
    session: AsyncSession,
    *,
    admin_email: str,
    admin_password: str,
    admin_name: str = "Admin",
    engineer_domain: str | None = None,
    default_password: str = "",
) -> list[Seeded]:
    email = normalise_email(admin_email)
    if not is_valid_email(email):
        raise AppError("invalid_email", "ADMIN_EMAIL is not a valid email address.")
    name = " ".join(admin_name.split()) or "Admin"
    problem = password_problem(admin_password, full_name=name, email=email)
    if problem:
        raise AppError("weak_password", f"ADMIN_PASSWORD: {problem}")
    problem = password_problem(default_password)
    if problem:
        raise AppError("weak_password", f"DEFAULT_ENGINEER_PASSWORD: {problem}")
    domain = (engineer_domain or email.split("@", 1)[1]).strip().lower()
    if not is_valid_email(f"engineer01@{domain}"):
        raise AppError("invalid_email", "ENGINEER_EMAIL_DOMAIN is not a valid email domain.")

    results = [
        await _ensure(
            session,
            full_name=name,
            email=email,
            role=ADMIN_ROLE,
            password=admin_password,
        )
    ]
    for n in range(1, DEV_ENGINEER_COUNT + 1):
        results.append(
            await _ensure(
                session,
                full_name=f"Engineer {n:02d}",
                email=engineer_email(n, domain),
                role=ENGINEER_ROLE,
                password=default_password,
            )
        )
    return results
