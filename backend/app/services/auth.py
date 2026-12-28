"""Passwords, sign-in, sessions and the limit on repeated attempts.

Passwords are hashed with Argon2id and never stored, returned or logged in plain form. A failed sign-in always gives
the same answer, whether the email is unknown, the password is wrong or the account is deactivated, and an unknown
email still costs one hash check so the answer takes as long either way. The one exception is the right temporary
password after it has expired: that answer says so.
"""

import asyncio
import hashlib
import re
import secrets
import string
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.domain.password_rules import password_problem
from app.errors import AppError
from app.models import LoginAttempt, RememberedBrowser, User, UserSession
from app.services import audit

SESSION_COOKIE = "projectone_session"
BROWSER_COOKIE = "projectone_browser"
# the first number of the database locks sign-in takes; the second is made from the email or the address
EMAIL_LOCK, ADDRESS_LOCK = 7101, 7102
TEMPORARY_PASSWORD_LIFE = timedelta(hours=48)
_READABLE = "".join(c for c in string.ascii_letters + string.digits if c not in "0O1lI")
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

_hasher = PasswordHasher()
# Checked against when the email is unknown, so an unknown email takes as long as a wrong password
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe(16))


def utcnow() -> datetime:
    return datetime.now(UTC)


def normalise_email(email: str) -> str:
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    return bool(EMAIL.match(email)) and len(email) <= 254


def _verify(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


async def hash_password(password: str) -> str:
    """Hashing takes tens of milliseconds on purpose; it runs off the event loop so other requests are not held up."""
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    return await asyncio.to_thread(_verify, password_hash, password)


def generate_password() -> str:
    """A random password that meets the password rules: 16 characters (about 93 bits) in groups of four, without the
    ones that are easily misread (0 and O, 1, l and I), because it may be read out or typed from a phone."""
    while True:
        groups = ("".join(secrets.choice(_READABLE) for _ in range(4)) for _ in range(4))
        password = "-".join(groups)
        if password_problem(password) is None:
            return password


async def give_temporary_password(session: AsyncSession, user: User) -> str:
    """Replaces the account's password with a random one and signs the account out everywhere. The password is
    returned this once, for whoever asked; only its hash is kept. It must be changed at the next sign-in."""
    password = generate_password()
    user.password_hash = await hash_password(password)
    user.must_change_password = True
    user.temporary_password_expires_at = utcnow() + TEMPORARY_PASSWORD_LIFE
    await end_all_sessions(session, user.id)
    await forget_browsers(session, user.id)
    return password


def temporary_password_expired(user: User) -> bool:
    return user.temporary_password_expires_at is not None and user.temporary_password_expires_at <= utcnow()


async def lock_account(session: AsyncSession, user: User) -> None:
    """Reads the account again and holds its row until the transaction ends, so a reset, a password change, a
    deactivation and a sign-in of the same account happen one after the other."""
    await session.refresh(user, with_for_update=True)


def token_key(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass
class SignIn:
    user: User | None
    token: str | None
    error: AppError | None
    browser_token: str | None = None


INVALID = AppError("invalid_credentials", "That email and password do not match.", status=401)
# Given only to someone who typed the right temporary password, so it tells a person who is guessing nothing
EXPIRED = AppError(
    "temporary_password_expired", "This temporary password has expired. Ask your Admin for a new one.", status=401
)


async def _one_at_a_time(session: AsyncSession, email: str, ip: str) -> None:
    """Makes sign-ins for the same email, and from the same address, wait for each other until the transaction ends.
    The email always comes first, so two sign-ins can never wait for each other in a circle."""
    for kind, value in ((EMAIL_LOCK, email), (ADDRESS_LOCK, ip)):
        await session.execute(select(func.pg_advisory_xact_lock(kind, func.hashtext(value))))


async def _remembered(session: AsyncSession, token: str | None, email: str) -> uuid.UUID | None:
    """The remembered browser this cookie stands for, if the person with this email has signed in there before."""
    if not token:
        return None
    query = (
        select(RememberedBrowser.id)
        .join(User, User.id == RememberedBrowser.user_id)
        .where(
            RememberedBrowser.token_hash == token_key(token),
            RememberedBrowser.expires_at > utcnow(),
            User.email == email,
        )
    )
    return (await session.execute(query)).scalar_one_or_none()


async def _remember(session: AsyncSession, settings: Settings, user: User, token: str | None) -> str:
    """Remembers this browser for the user and returns its new cookie. The cookie changes at every sign-in, so a copy
    of an old one is worth nothing; the other people remembered in this browser move to the new one with it."""
    now = utcnow()
    await session.execute(delete(RememberedBrowser).where(RememberedBrowser.expires_at <= now))
    fresh = secrets.token_urlsafe(32)
    if token:
        same = RememberedBrowser.token_hash == token_key(token)
        await session.execute(update(RememberedBrowser).where(same).values(token_hash=token_key(fresh)))
    until = now + timedelta(days=settings.remembered_browser_days)
    mine = (RememberedBrowser.token_hash == token_key(fresh), RememberedBrowser.user_id == user.id)
    known = await session.execute(
        update(RememberedBrowser).where(*mine).values(expires_at=until).returning(RememberedBrowser.id)
    )
    if known.scalar_one_or_none() is None:
        session.add(RememberedBrowser(token_hash=token_key(fresh), user_id=user.id, created_at=now, expires_at=until))
    return fresh


async def forget_browsers(session: AsyncSession, user_id: uuid.UUID) -> None:
    await session.execute(delete(RememberedBrowser).where(RememberedBrowser.user_id == user_id))


async def sign_in(
    session: AsyncSession, settings: Settings, email: str, password: str, ip: str, browser_token: str | None = None
) -> SignIn:
    """Checks the limit, then the password, then the limit again while no other attempt for the same email or address
    can be counted or recorded, so attempts sent together are limited like attempts sent one by one. A checked attempt
    is recorded either way, so the caller must commit even when this returns an error; that is why it returns the error
    instead of raising it.

    A browser this person has signed in with before is held only to its own failures, not to those of others for the
    same email. The limit of the address holds for every browser."""
    now = utcnow()
    key = normalise_email(email)[:254]
    since = now - timedelta(minutes=settings.login_window_minutes)
    await session.execute(delete(LoginAttempt).where(LoginAttempt.at < now - timedelta(days=1)))

    async def failures(column: Any, value: str | uuid.UUID) -> int:
        query = select(func.count()).where(column == value, LoginAttempt.succeeded.is_(False), LoginAttempt.at >= since)
        return int((await session.execute(query)).scalar_one())

    async def limited(browser: uuid.UUID | None) -> bool:
        own = failures(LoginAttempt.browser_id, browser) if browser else failures(LoginAttempt.email, key)
        return (
            await own >= settings.login_max_failures_per_email
            or await failures(LoginAttempt.ip, ip) >= settings.login_max_failures_per_ip
        )

    refused = SignIn(
        None,
        None,
        AppError(
            "too_many_attempts",
            f"Too many sign-in attempts. Wait {settings.login_window_minutes} minutes and try again.",
            status=429,
        ),
    )
    if await limited(await _remembered(session, browser_token, key)):
        return refused

    user = (await session.execute(select(User).where(User.email == key))).scalar_one_or_none()
    matches = await verify_password(user.password_hash if user else None, password)
    # taken after the slow password check, so it is held only until this attempt is recorded and committed
    await _one_at_a_time(session, key, ip)
    # asked again: a reset or another sign-in may have cancelled this browser's cookie in the meantime
    browser = await _remembered(session, browser_token, key)
    if await limited(browser):
        return refused
    if user is not None:
        checked = user.password_hash
        await lock_account(session, user)
        matches = matches and user.password_hash == checked  # not if it was replaced during the check
    ok = user is not None and matches and user.is_active
    session.add(LoginAttempt(email=key, ip=ip[:64], succeeded=ok, at=now, browser_id=browser))
    if not ok or user is None:
        await session.flush()
        return SignIn(None, None, INVALID)
    if temporary_password_expired(user):
        await session.flush()
        return SignIn(None, None, EXPIRED)

    # only its hash is stored, so an old password can be held against the rules only here, while it is being typed
    if password_problem(password, full_name=user.full_name, email=user.email):
        user.must_change_password = True
    user.last_login_at = now
    token = secrets.token_urlsafe(32)
    session.add(
        UserSession(
            id=token_key(token),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=settings.session_max_hours),
        )
    )
    await audit.record(session, actor=user, action="signed_in", subject_type="user", subject_id=str(user.id))
    return SignIn(user, token, None, await _remember(session, settings, user, browser_token))


async def session_user(
    session: AsyncSession, settings: Settings, token: str, *, touch: bool
) -> tuple[User | None, UserSession | None]:
    """The user a session cookie belongs to, or None when the session is unknown, idle too long, past its end, or
    its account is deactivated. `touch` is false for background polling, so polling alone never keeps a session
    alive."""
    row = await session.get(UserSession, token_key(token))
    now = utcnow()
    if (
        row is None
        or row.expires_at <= now
        or row.last_seen_at + timedelta(minutes=settings.session_idle_minutes) <= now
    ):
        return None, None
    user = await session.get(User, row.user_id)
    if user is None or not user.is_active:
        return None, None
    # Written at most once a minute, so a busy screen does not write on every request
    if touch and now - row.last_seen_at > timedelta(minutes=1):
        row.last_seen_at = now
    return user, row


async def end_session(session: AsyncSession, token: str) -> None:
    await session.execute(delete(UserSession).where(UserSession.id == token_key(token)))


async def end_all_sessions(session: AsyncSession, user_id: uuid.UUID, *, keep: str | None = None) -> None:
    query = delete(UserSession).where(UserSession.user_id == user_id)
    if keep:
        query = query.where(UserSession.id != keep)
    await session.execute(query)


async def change_password(
    session: AsyncSession,
    user: User,
    current: str,
    new: str,
    keep_session: str | None,
) -> None:
    await lock_account(session, user)
    if not await verify_password(user.password_hash, current):
        raise AppError("wrong_password", "The current password is not right.", status=400)
    if temporary_password_expired(user):
        raise AppError(EXPIRED.code, EXPIRED.message, status=400)
    problem = password_problem(new, full_name=user.full_name, email=user.email)
    if problem:
        raise AppError("weak_password", problem, status=400)
    if new == current:
        raise AppError("weak_password", "Choose a password different from the current one.", status=400)
    user.password_hash = await hash_password(new)
    user.must_change_password = False
    user.temporary_password_expires_at = None
    await end_all_sessions(session, user.id, keep=keep_session)
    await forget_browsers(session, user.id)
    await audit.record(session, actor=user, action="password_changed", subject_type="user", subject_id=str(user.id))
