"""The password rules, and what happens to an account whose old password does not meet them."""

import pytest
from sqlalchemy import select

from app.db import Database
from app.domain.password_rules import MAX_PASSWORD_LENGTH, password_problem
from app.models import User
from app.services.accounts import seed_accounts
from app.services.auth import hash_password
from tests.conftest import Clients
from tests.test_accounts_and_access import PASSWORD, login, make_user, signed_in

OLD = "old weak password"


@pytest.mark.parametrize(
    ("password", "says"),
    [
        ("Ab1!xyzwv", "at least 10"),
        ("Ab1!" + "xyzwv" * 40, f"at most {MAX_PASSWORD_LENGTH}"),
        ("tall-ladder-42", "uppercase"),
        ("TALL-LADDER-42", "lowercase"),
        ("Tall-ladder-xx", "number"),
        ("Tallladder42", "special"),
        ("Tall ladder 42", "special"),
    ],
)
def test_each_missing_part_is_named(password: str, says: str) -> None:
    assert says in (password_problem(password) or "")


@pytest.mark.parametrize("password", ["Tall-ladder-42", "Zu9#kelpWharf", "Überfahrt#27x", "Monkey-Dragon-Winter-7"])
def test_a_password_that_meets_every_rule_is_accepted(password: str) -> None:
    assert password_problem(password, full_name="Priya Shah", email="p.shah@test.com") is None


@pytest.mark.parametrize("password", ["xPRIYAx-2718", "2718-shahXyz!", "P.Shah-27184", "Q1-p.shah@test.com"])
def test_a_password_cannot_hold_the_name_or_the_email(password: str) -> None:
    problem = password_problem(password, full_name="Priya Shah", email="p.shah@test.com")
    assert problem == "Leave your name and email out of the password."
    assert password_problem(password, full_name="Someone Else", email="other@test.com") is None


def test_a_very_short_part_of_a_name_is_not_held_against_a_password() -> None:
    assert password_problem("Tall-ladder-42", full_name="Al Ta", email="al@test.com") is None


@pytest.mark.parametrize(
    "password",
    [
        "Password@123",
        "P@ssw0rd2026!",
        "Welcome@2026",
        "Qwerty@12345",
        "Admin@Welcome1",
        "Abcdefgh1!",
        "Aaaaaaaa1!",
        "1qaz@WSX3edc",
        "Mumbai#40001",
        "ProjectOne@1",
    ],
)
def test_a_common_password_is_refused_however_it_is_dressed_up(password: str) -> None:
    assert "too common" in (password_problem(password) or "")


async def test_an_old_password_that_breaks_the_rules_must_be_changed_at_the_next_sign_in(
    make_client: Clients, database: Database
) -> None:
    await make_user(database, "eng@test.com", name="Ravi Kumar")
    async with database.sessions() as session, session.begin():
        user = (await session.execute(select(User).where(User.email == "eng@test.com"))).scalar_one()
        user.password_hash = await hash_password(OLD)
    client = await signed_in(make_client, "eng@test.com", OLD)
    assert (await client.get("/me")).json()["must_change_password"] is True
    assert (await client.get("/my/projects")).json()["code"] == "password_change_required"

    async def change(new: str) -> tuple[int, str]:
        body = {"current_password": OLD, "new_password": new}
        answer = await client.post("/auth/change-password", json=body)
        return answer.status_code, answer.json().get("message", "")

    assert await change("tall-ladder-42") == (400, "Add an uppercase letter.")
    assert await change("Kumar-ladder-42") == (400, "Leave your name and email out of the password.")
    assert (await change("Password@123"))[0] == 400
    assert (await client.get("/my/projects")).status_code == 403
    assert (await change("Tall-ladder-42"))[0] == 200
    assert (await client.get("/my/projects")).status_code == 200
    again = await login(make_client(), "eng@test.com", "Tall-ladder-42")
    assert again.json()["must_change_password"] is False


async def test_a_wrong_password_never_marks_the_account(make_client: Clients, database: Database) -> None:
    await make_user(database, "eng@test.com")
    assert (await login(make_client(), "eng@test.com", "weak")).status_code == 401
    assert (await login(make_client(), "eng@test.com", PASSWORD)).json()["must_change_password"] is False


async def test_the_seed_refuses_an_admin_password_that_breaks_the_rules(database: Database) -> None:
    async with database.sessions() as session:
        with pytest.raises(Exception, match="ADMIN_PASSWORD: Leave your name"):
            await seed_accounts(
                session, admin_email="boss@test.com", admin_password="Boss-ladder-42", default_password="Starter-pass-1"
            )
