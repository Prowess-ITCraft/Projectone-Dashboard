"""Accounts managed by an Admin: add or edit an engineer, reset a password, deactivate and reactivate. A new or reset
account gets a random temporary password. The Admin who asked sees it once, only its hash is stored, and it stops
working after 48 hours. A password a person chose is never readable by anyone. Admin accounts are created and reset
only on the server (app/services/accounts.py); here they can be deactivated and reactivated, but never the last usable
one."""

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
    forget_browsers,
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


def _name(full_name: str) -> str:
    name = " ".join(full_name.split())
    if not name or len(name) > NAME_MAX:
        raise AppError("invalid_name", "Enter the engineer's full name.", status=400)
    return name


async def _free_email(session: AsyncSession, email: str, *, own: uuid.UUID | None = None) -> str:
    """The email as it is stored, when no account but `own` has it."""
    address = normalise_email(email)
    if not is_valid_email(address):
        raise AppError("invalid_email", "Enter a valid email address.", status=400)
    holder = (await session.execute(select(User.id).where(User.email == address))).scalar_one_or_none()
    if holder is not None and holder != own:
        raise AppError("email_taken", "An account with this email already exists.", status=409)
    return address


async def add_engineer(session: AsyncSession, actor: User, full_name: str, email: str) -> tuple[User, str]:
    await _require_admin(session, actor)
    name = _name(full_name)
    address = await _free_email(session, email)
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


async def edit_engineer(
    session: AsyncSession, actor: User, user_id: uuid.UUID, full_name: str, email: str
) -> tuple[User, str | None]:
    """Changes an engineer's name, their email or both. A new email may be another person's mailbox, so it signs the
    account out everywhere and replaces the password; the new temporary one is returned this once."""
    await _require_admin(session, actor)
    user = await _target(session, user_id)
    if user.role != ENGINEER_ROLE:
        raise AppError("not_an_engineer", "Only an engineer's account can be edited here.", status=409)
    name = _name(full_name)
    address = await _free_email(session, email, own=user.id)

    async def record(action: str, before: dict[str, str], after: dict[str, str]) -> None:
        await audit.record(
            session,
            actor=actor,
            action=action,
            subject_type="user",
            subject_id=str(user.id),
            subject_label=name,
            before=before,
            after=after,
        )

    if name != user.full_name:
        await record("user_renamed", {"full_name": user.full_name}, {"full_name": name})
        user.full_name = name
    if address == user.email:
        return user, None
    await record("user_email_changed", {"email": user.email}, {"email": address})
    user.email = address
    return user, await give_temporary_password(session, user)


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
        await forget_browsers(session, user.id)
    await audit.record(
        session,
        actor=actor,
        action="user_activated" if active else "user_deactivated",
        subject_type="user",
        subject_id=str(user.id),
        subject_label=user.full_name,
    )
    return user
