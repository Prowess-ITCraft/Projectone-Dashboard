import uuid

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, SessionDep
from app.models import User
from app.schemas.common import EditedEngineerOut, EditEngineerIn, NewEngineerIn, UserOut, UserWithPasswordOut
from app.services import users

router = APIRouter(prefix="/users", tags=["users"])


def _out(user: User) -> UserOut:
    return UserOut.model_validate(user, from_attributes=True)


def _once(response: Response, user: User, password: str) -> UserWithPasswordOut:
    """The one answer that carries a temporary password. No browser or proxy may keep it."""
    response.headers["Cache-Control"] = "no-store"
    return UserWithPasswordOut(user=_out(user), temporary_password=password)


@router.get("", response_model=list[UserOut])
async def list_users(user: CurrentUser, session: SessionDep) -> list[UserOut]:
    return [_out(u) for u in await users.list_users(session, user)]


@router.post("", response_model=UserWithPasswordOut, status_code=201)
async def add_engineer(
    body: NewEngineerIn, user: CurrentUser, session: SessionDep, response: Response
) -> UserWithPasswordOut:
    created, password = await users.add_engineer(session, user, body.full_name, body.email)
    return _once(response, created, password)


@router.patch("/{user_id}", response_model=EditedEngineerOut)
async def edit_engineer(
    user_id: uuid.UUID, body: EditEngineerIn, user: CurrentUser, session: SessionDep, response: Response
) -> EditedEngineerOut:
    edited, password = await users.edit_engineer(session, user, user_id, body.full_name, body.email)
    response.headers["Cache-Control"] = "no-store"
    return EditedEngineerOut(user=_out(edited), temporary_password=password)


@router.post("/{user_id}/reset-password", response_model=UserWithPasswordOut)
async def reset_password(
    user_id: uuid.UUID, user: CurrentUser, session: SessionDep, response: Response
) -> UserWithPasswordOut:
    target, password = await users.reset_password(session, user, user_id)
    return _once(response, target, password)


@router.post("/{user_id}/deactivate", response_model=UserOut)
async def deactivate(user_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> UserOut:
    return _out(await users.set_active(session, user, user_id, False))


@router.post("/{user_id}/activate", response_model=UserOut)
async def activate(user_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> UserOut:
    return _out(await users.set_active(session, user, user_id, True))
