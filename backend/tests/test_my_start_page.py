"""What /my/projects adds for an engineer's start page: when they last worked on a project, its work type and
modules, and the step to do next. Temporary accounts made by each test."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import update

from app.models import ChecklistStep, ProjectChecklist
from tests.test_handover import Team, team  # noqa: F401  (the fixture)


async def mine(t: Team) -> dict[str, object]:
    found = (await t.first.get("/my/projects")).json()
    assert len(found) == 1
    project: dict[str, object] = found[0]
    return project


async def test_before_any_work_the_next_step_is_the_first_one(team: Team) -> None:  # noqa: F811
    project = await mine(team)
    assert project["last_worked_at"] is None
    assert project["work_type"] == "new"
    assert project["next_step"] == {
        "number": 1,
        "title": "Rack the server",
        "module_type": None,
        "evidence_required": True,
        "evidence_hint": "",
    }


async def test_finishing_a_step_moves_the_next_step_on_and_sets_the_last_work_time(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    await team.finish(team.first, 1)
    project = await mine(team)
    assert project["last_worked_at"] is not None
    assert project["next_step"]["number"] == 3  # type: ignore[index]
    assert project["next_step"]["title"] == "Label the cables"  # type: ignore[index]
    assert (project["steps_done"], project["step_count"]) == (2, 5)


async def test_the_next_step_is_numbered_as_the_checklist_shows_it_and_skips_hidden_steps(team: Team) -> None:  # noqa: F811
    async with team.database.sessions() as session, session.begin():
        await session.execute(update(ChecklistStep).where(ChecklistStep.id == team.steps[0]).values(applies=False))
    project = await mine(team)
    assert project["step_count"] == 4
    assert project["next_step"]["number"] == 1  # type: ignore[index]
    assert project["next_step"]["title"] == "Cable the server"  # type: ignore[index]


async def test_work_type_and_modules_come_from_the_published_checklists(team: Team) -> None:  # noqa: F811
    async with team.database.sessions() as session, session.begin():
        await session.execute(
            update(ProjectChecklist)
            .where(ProjectChecklist.project_id == team.project)
            .values(work_type="existing", module_type="server", published_at=datetime.now(UTC) - timedelta(days=1))
        )
    project = await mine(team)
    assert project["work_type"] == "existing"
    assert project["module_types"] == ["server"]
    assert project["next_step"]["module_type"] == "server"  # type: ignore[index]


async def test_another_engineers_work_is_not_my_last_work(team: Team) -> None:  # noqa: F811
    await team.finish(team.first, 0)
    await team.assign("first", "second")
    other = (await team.second.get("/my/projects")).json()[0]
    assert other["last_worked_at"] is None
    assert other["steps_done"] == 1
