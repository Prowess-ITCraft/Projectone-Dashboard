from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.errors import forbidden, not_signed_in
from app.models import RoleAction, User

# where in session.info the actions read for each role are kept
KNOWN_ACTIONS = "role_actions"


async def actions_for(session: AsyncSession, role_key: str) -> list[str]:
    rows = await session.execute(select(RoleAction.action).where(RoleAction.role_key == role_key))
    return sorted(rows.scalars())


async def can(session: AsyncSession, user: User | None, action: str) -> bool:
    """The single permission check. It reads the role_actions rows, so a new role or action is data. A role's rows are
    read once and kept on the session, which lasts one request: nothing is remembered between requests."""
    if user is None or not user.is_active:
        return False
    known: dict[str, set[str]] = session.info.setdefault(KNOWN_ACTIONS, {})
    if user.role not in known:
        known[user.role] = set(await actions_for(session, user.role))
    return action in known[user.role]


async def require(session: AsyncSession, user: User | None, action: str, message: str) -> User:
    if user is None:
        raise not_signed_in()
    if not await can(session, user, action):
        raise forbidden(message)
    return user
