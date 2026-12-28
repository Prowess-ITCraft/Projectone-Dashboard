"""Accounts managed by an Admin: add an engineer, reset a password, deactivate and reactivate. A new or reset account
gets a random temporary password. The Admin who asked sees it once, only its hash is stored, and it stops working after
48 hours. A password a person chose is never readable by anyone. Admin accounts are created and reset only on the server
(app/services/accounts.py); here they can be deactivated and reactivated, but never the last usable one."""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.role_matrix import ADMIN_ROLE, ENGINEER_ROLE
from app.errors import AppError, not_found
from app.models import User
from app.services import audit
from app.services.accounts import NAME_MAX, one_admin_change_at_a_time, usable_admins
from app.services.auth import (
    end_all_sessions,
    give_temporary_password,
    is_valid_email,
    lock_account,
    normalise_email,
)
from app.services.permissions import require


async def _require_admin(session: AsyncSession, actor: User) -> None:
    await require(session, actor, "manage_users", "Only an Admin can manage users.")


async def list_users(session: AsyncSession, actor: User) -> list[User]:
    await _require_admin(session, actor)
    rows = await session.execute(select(User).order_by(User.role, User.full_name))
    return list(rows.scalars())


async def add_engineer(session: AsyncSession, actor: User, full_name: str, email: str) -> tuple[User, str]:
    await _require_admin(session, actor)
    name = " ".join(full_name.split())
    address = normalise_email(email)
    if not name or len(name) > NAME_MAX:
        raise AppError("invalid_name", "Enter the engineer's full name.", status=400)
    if not is_valid_email(address):
        raise AppError("invalid_email", "Enter a valid email address.", status=400)
    if (await session.execute(select(User).where(User.email == address))).scalar_one_or_none():
        raise AppError("email_taken", "An account with this email already exists.", status=409)
    user = User(full_name=name, email=address, role=ENGINEER_ROLE)
    session.add(user)
    await session.flush()
    password = await give_temporary_password(session, user)
    await audit.record(
        session, actor=actor, action="user_added", subject_type="user", subject_id=str(user.id), subject_label=name
    )
    return user, password


async def _target(session: AsyncSession, user_id: uuid.UUID) -> User:
    user = await session.get(User, user_id)
    if user is None:
        raise not_found("That account does not exist.")
    await lock_account(session, user)
    return user


async def reset_password(session: AsyncSession, actor: User, user_id: uuid.UUID) -> tuple[User, str]:
    await _require_admin(session, actor)
    user = await _target(session, user_id)
    if user.role == ADMIN_ROLE:
        raise AppError(
            "admin_reset_on_server",
            "An Admin's password can be reset only with a command on the server. Nothing was changed.",
            status=409,
        )
    password = await give_temporary_password(session, user)
    await audit.record(
        session,
        actor=actor,
        action="password_reset",
        subject_type="user",
        subject_id=str(user.id),
        subject_label=user.full_name,
    )
    return user, password


async def set_active(session: AsyncSession, actor: User, user_id: uuid.UUID, active: bool) -> User:
    await _require_admin(session, actor)
    if not active:
        await one_admin_change_at_a_time(session)
    user = await _target(session, user_id)
    if user.id == actor.id and not active:
        raise AppError("cannot_deactivate_self", "You cannot deactivate your own account.", status=400)
    if user.role == ADMIN_ROLE and not active and not await usable_admins(session, without=user.id):
        raise AppError(
            "last_admin", "This is the last Admin who can sign in, so the account cannot be deactivated.", status=409
        )
    user.is_active = active
    if not active:
        await end_all_sessions(session, user.id)
    await audit.record(
        session,
        actor=actor,
        action="user_activated" if active else "user_deactivated",
        subject_type="user",
        subject_id=str(user.id),
        subject_label=user.full_name,
    )
    return user
