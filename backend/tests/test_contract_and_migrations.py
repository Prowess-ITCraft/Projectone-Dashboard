"""Two guards that do not depend on any one feature:

1. Nothing financial may appear in the API document or in any table column. Project One holds no financial data,
   so a field with one of these names appearing anywhere is a defect, found here before a screen ever sees it.
2. The migrations apply, undo and reapply cleanly, and they describe exactly the models.
"""

import importlib.util
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import Database
from app.domain import role_matrix
from app.main import create_app
from app.models import Base
from tests.conftest import BACKEND, Clients, migrate, scratch_database, settings_for

# Whole words, after splitting on underscores, hyphens and capital letters. Counts are named `count`, never `total`.
DENY = {
    "rate", "rates", "amount", "amounts", "price", "prices", "pricing", "tax", "taxes", "gst", "total", "totals",
    "payment", "payments", "bank", "cost", "costs", "margin", "invoice_value", "subtotal", "grand",
}  # fmt: skip


def words(name: str) -> set[str]:
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name)
    return {w for w in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if w}


def financial_names(names: list[str]) -> list[str]:
    return sorted({n for n in names if words(n) & DENY})


def schema_names(document: dict[str, Any]) -> list[str]:
    """Every property, parameter and path segment name in an OpenAPI document."""
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    found.extend(value.keys())
                if key == "name" and isinstance(value, str):
                    found.append(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(document)
    for path in document.get("paths", {}):
        found.extend(seg.strip("{}") for seg in path.split("/") if seg)
    return found


def test_the_scanner_catches_financial_names_in_every_style() -> None:
    names = [
        "unit_rate",
        "grandTotal",
        "payment-terms",
        "bankAccount",
        "cost",
        "margin_pct",
        "order_amount",
        "GSTIN",
    ]
    assert financial_names(names) == [
        "bankAccount",
        "cost",
        "grandTotal",
        "margin_pct",
        "order_amount",
        "payment-terms",
        "unit_rate",
    ]


def test_the_scanner_leaves_ordinary_names_alone() -> None:
    names = [
        "username",
        "display_name",
        "actions",
        "request_id",
        "status",
        "gstin",
        "count",
        "moderate",
        "generate",
    ]
    assert financial_names(names) == []


def test_the_scanner_finds_names_in_a_document() -> None:
    document = {
        "paths": {"/orders/{order_total}": {}},
        "components": {"schemas": {"Line": {"properties": {"title": {}, "unitPrice": {}}}}},
    }
    assert financial_names(schema_names(document)) == ["order_total", "unitPrice"]


async def test_the_api_document_has_no_financial_field(make_client: Clients, database: Database) -> None:
    document = (await make_client().get("/openapi.json")).json()
    assert financial_names(schema_names(document)) == []
    for env in ("staging", "production"):
        # not served there, but the routes are the same code
        other = create_app(settings_for(env), database).openapi()
        assert other["paths"]
        assert financial_names(schema_names(other)) == []


def test_no_table_has_a_financial_column() -> None:
    columns = [f"{t.name}.{c.name}" for t in Base.metadata.tables.values() for c in t.columns]
    tables = list(Base.metadata.tables)
    assert financial_names(tables) == []
    assert financial_names([c.split(".")[1] for c in columns]) == []


async def test_the_openapi_document_is_served_in_development_only(make_client: Clients) -> None:
    response: httpx.Response = await make_client().get("/openapi.json")
    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Project One API"
    for env in ("staging", "production"):
        assert (await make_client(env).get("/openapi.json")).status_code == 404


async def test_migrations_apply_undo_and_apply_again(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url)
        await migrate(url, "base", down=True)
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            tables = (
                (
                    await conn.execute(
                        text("SELECT table_name FROM information_schema.tables WHERE table_schema='public'")
                    )
                )
                .scalars()
                .all()
            )
        await engine.dispose()
        assert set(tables) <= {"alembic_version"}
        await migrate(url)


async def test_the_migrations_describe_exactly_the_models(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url)
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            diff = await conn.run_sync(lambda sync: compare_metadata(MigrationContext.configure(sync), Base.metadata))
        await engine.dispose()
    assert diff == []


def test_the_frozen_matrix_in_the_migration_equals_the_application_matrix() -> None:
    path = Path(BACKEND) / "migrations" / "versions" / "0003_accounts_projects_assignments.py"
    spec = importlib.util.spec_from_file_location("migration_0003", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.ROLES == role_matrix.ROLES
    # 0003 froze the matrix as it was then; 0005 (20 Nov 2026) replaced the engineer's actions and added one for Admin
    later = Path(BACKEND) / "migrations" / "versions" / "0005_engineer_checklist.py"
    spec5 = importlib.util.spec_from_file_location("migration_0005", later)
    assert spec5 and spec5.loader
    module5 = importlib.util.module_from_spec(spec5)
    spec5.loader.exec_module(module5)
    # 0009 (engineer-added steps) gave the engineer one more action
    later9 = Path(BACKEND) / "migrations" / "versions" / "0009_engineer_added_steps.py"
    spec9 = importlib.util.spec_from_file_location("migration_0009", later9)
    assert spec9 and spec9.loader
    module9 = importlib.util.module_from_spec(spec9)
    spec9.loader.exec_module(module9)
    assert tuple(module5.NEW_ENGINEER) + tuple(module9.ENGINEER_ADDED) == role_matrix.ENGINEER_ACTIONS
    # 0006 (27 Nov 2026) added manage_sop for Admin only; engineers got nothing new
    # 0010 (customer lookup sheets) added manage_lookup for Admin only
    later10 = Path(BACKEND) / "migrations" / "versions" / "0010_project_lookups.py"
    spec10 = importlib.util.spec_from_file_location("migration_0010", later10)
    assert spec10 and spec10.loader
    module10 = importlib.util.module_from_spec(spec10)
    spec10.loader.exec_module(module10)
    # 0017 (evidence review) added review_checklist for Admin only
    later17 = Path(BACKEND) / "migrations" / "versions" / "0017_evidence_review.py"
    spec17 = importlib.util.spec_from_file_location("migration_0017", later17)
    assert spec17 and spec17.loader
    module17 = importlib.util.module_from_spec(spec17)
    spec17.loader.exec_module(module17)
    added = {"manage_checklist", "manage_sop", *module10.ADMIN_ADDED, *module17.ADMIN_ADDED}
    assert set(module.ADMIN) | added == set(role_matrix.ADMIN_ACTIONS)


async def _assignment_columns(url: str) -> set[str]:
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        found = (
            await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'project_assignments'")
            )
        ).scalars()
        columns = set(found)
    await engine.dispose()
    return columns


async def test_migration_0008_adds_the_handover_column_and_undoes_it(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0007")
        assert "handed_over_to" not in await _assignment_columns(url)
        await migrate(url, "0008")
        assert "handed_over_to" in await _assignment_columns(url)
        # the foreign key keeps the default behaviour: deleting a user is refused, never turned into a removal
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            rule = (
                await conn.execute(
                    text(
                        "SELECT rc.delete_rule FROM information_schema.referential_constraints rc "
                        "WHERE rc.constraint_name = 'fk_project_assignments_handed_over_to_users'"
                    )
                )
            ).scalar_one()
        await engine.dispose()
        assert rule == "NO ACTION"
        await migrate(url, "0007", down=True)
        columns = await _assignment_columns(url)
        assert "handed_over_to" not in columns and "removed_at" in columns
        await migrate(url)


async def _step_columns(url: str) -> set[str]:
    engine = create_async_engine(url)
    async with engine.connect() as conn:
        found = (
            await conn.execute(
                text("SELECT column_name FROM information_schema.columns WHERE table_name = 'checklist_steps'")
            )
        ).scalars()
        columns = set(found)
    await engine.dispose()
    return columns


async def test_migration_0009_keeps_existing_steps_standard_and_undoes_cleanly(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0008")
        engine = create_async_engine(url)
        async with engine.begin() as conn:  # a database that already has a step
            await conn.execute(
                text(
                    "INSERT INTO customers (id, number, name, created_at, data) "
                    "VALUES ('00000000-0000-0000-0000-000000000001', 'C1', 'Acme', now(), '{}')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO projects (id, number, customer_id, status, created_at, data) VALUES "
                    "('00000000-0000-0000-0000-000000000002', 'P1', '00000000-0000-0000-0000-000000000001', "
                    "'in_progress', now(), '{}')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO project_checklists (id, project_id, work_type, status) VALUES "
                    "('00000000-0000-0000-0000-000000000003', '00000000-0000-0000-0000-000000000002', 'new', "
                    "'published')"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO checklist_steps (id, project_id, checklist_id, phase, position, title) VALUES "
                    "('00000000-0000-0000-0000-000000000004', '00000000-0000-0000-0000-000000000002', "
                    "'00000000-0000-0000-0000-000000000003', 'installation', 1, 'Unbox')"
                )
            )
        await engine.dispose()
        await migrate(url, "0009")
        assert {"added_by", "added_at", "add_reason", "instructions"} <= await _step_columns(url)
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            row = (
                await conn.execute(text("SELECT added_by, added_at, add_reason, instructions FROM checklist_steps"))
            ).one()
            rule = (
                await conn.execute(
                    text(
                        "SELECT delete_rule FROM information_schema.referential_constraints "
                        "WHERE constraint_name = 'fk_checklist_steps_added_by_users'"
                    )
                )
            ).scalar_one()
            action = (
                (await conn.execute(text("SELECT role_key FROM role_actions WHERE action = 'add_step'")))
                .scalars()
                .all()
            )
        assert tuple(row) == (None, None, None, "")  # the existing step stays standard
        assert rule == "NO ACTION" and action == ["engineer"]
        async with engine.begin() as conn:
            try:
                await conn.execute(text("UPDATE checklist_steps SET add_reason = 'half set'"))
                half_set_refused = False
            except Exception:
                half_set_refused = True
        assert half_set_refused  # all three "added" columns are set together or not at all
        await engine.dispose()
        await migrate(url, "0008", down=True)
        assert not {"added_by", "added_at", "add_reason", "instructions"} & await _step_columns(url)
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM checklist_steps"))).scalar_one() == 1
            left = (
                await conn.execute(text("SELECT count(*) FROM role_actions WHERE action = 'add_step'"))
            ).scalar_one()
        await engine.dispose()
        assert left == 0
        await migrate(url)


async def test_migration_0010_adds_the_lookups_and_undoes_them(admin_url: str) -> None:
    async def state(url: str) -> tuple[bool, list[str]]:
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            table = (await conn.execute(text("SELECT to_regclass('public.project_lookups')"))).scalar_one()
            roles = (
                (await conn.execute(text("SELECT role_key FROM role_actions WHERE action = 'manage_lookup'")))
                .scalars()
                .all()
            )
        await engine.dispose()
        return table is not None, list(roles)

    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0009")
        assert await state(url) == (False, [])
        await migrate(url, "0010")
        assert await state(url) == (True, ["admin"])
        await migrate(url, "0009", down=True)
        assert await state(url) == (False, [])
        await migrate(url)


async def test_migration_0011_adds_the_engineer_values_and_undoes_them(admin_url: str) -> None:
    async def columns(url: str) -> set[str]:
        engine = create_async_engine(url)
        async with engine.connect() as conn:
            found = (
                await conn.execute(
                    text(
                        "SELECT table_name || '.' || column_name FROM information_schema.columns "
                        "WHERE table_name IN ('checklist_steps', 'checklist_evidence')"
                    )
                )
            ).scalars()
            names = set(found)
        await engine.dispose()
        return names

    added = {
        "checklist_steps.server_name",
        "checklist_steps.skipped_at",
        "checklist_steps.skipped_by",
        "checklist_steps.skip_reason",
        "checklist_evidence.slot",
    }
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0010")
        assert not added & await columns(url)
        await migrate(url, "0011")
        assert added <= await columns(url)
        await migrate(url, "0010", down=True)
        assert not added & await columns(url)
        await migrate(url)


async def test_migration_0012_adds_empty_options_to_existing_checklists_and_undoes_them(admin_url: str) -> None:
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0011")
        engine = create_async_engine(url)
        async with engine.begin() as conn:  # a database that already has a checklist
            await conn.execute(
                text(
                    "INSERT INTO customers (id, number, name, data, created_at) "
                    "VALUES (gen_random_uuid(), 'CUS-1', 'A', '{}', now())"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO projects (id, number, customer_id, status, data, created_at) "
                    "SELECT gen_random_uuid(), 'PRJ-1', id, 'in_progress', '{}', now() FROM customers"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO project_checklists (id, project_id, work_type) "
                    "SELECT gen_random_uuid(), id, 'new' FROM projects"
                )
            )
        await migrate(url, "0012")
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT options FROM project_checklists"))).scalar_one() == {}
        await migrate(url, "0011", down=True)
        async with engine.connect() as conn:
            found = await conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'project_checklists' AND column_name = 'options'"
                )
            )
            assert found.first() is None
        await engine.dispose()
        await migrate(url)


async def test_migration_0013_gives_existing_steps_no_answers_and_no_path_and_undoes_it(admin_url: str) -> None:
    added = ("answers", "step_key", "path_group", "applies", "blocked_reason")
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0012")
        engine = create_async_engine(url)
        async with engine.begin() as conn:  # a database that already has a checklist step
            await conn.execute(
                text(
                    "INSERT INTO customers (id, number, name, data, created_at) "
                    "VALUES (gen_random_uuid(), 'CUS-1', 'A', '{}', now())"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO projects (id, number, customer_id, status, data, created_at) "
                    "SELECT gen_random_uuid(), 'PRJ-1', id, 'in_progress', '{}', now() FROM customers"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO project_checklists (id, project_id, work_type) "
                    "SELECT gen_random_uuid(), id, 'new' FROM projects"
                )
            )
            await conn.execute(
                text(
                    "INSERT INTO checklist_steps (id, project_id, checklist_id, phase, position, title) "
                    "SELECT gen_random_uuid(), project_id, id, 'installation', 1, 'Unbox' FROM project_checklists"
                )
            )
        await migrate(url, "0013")
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("SELECT answers, step_key, path_group, applies, blocked_reason FROM checklist_steps")
                )
            ).one()
            assert tuple(row) == ({}, None, None, True, None)
        await migrate(url, "0012", down=True)
        async with engine.connect() as conn:
            found = await conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'checklist_steps' "
                    "AND column_name = ANY(:names)"
                ),
                {"names": list(added)},
            )
            assert found.first() is None
        await engine.dispose()
        await migrate(url)


async def test_migration_0017_puts_finished_steps_up_for_review_and_undoes_it(admin_url: str) -> None:
    """Completed and skipped steps wait for review whatever the state of their project; open ones do not."""
    async with scratch_database(admin_url, None) as url:
        await migrate(url, "0016")
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            for statement in (
                "INSERT INTO customers (id, number, name, data, created_at) "
                "VALUES (gen_random_uuid(), 'CUS-1', 'A', '{}', now())",
                "INSERT INTO users (id, email, full_name, role, password_hash) "
                "VALUES (gen_random_uuid(), 'e@test.com', 'Eng', 'engineer', 'x')",
                "INSERT INTO projects (id, number, customer_id, status, data, created_at) "
                "SELECT gen_random_uuid(), 'PRJ-' || s, id, s, '{}', now() "
                "FROM customers, unnest(ARRAY['in_progress', 'closed']) s",
                "INSERT INTO project_checklists (id, project_id, work_type, status) "
                "SELECT gen_random_uuid(), id, 'new', 'published' FROM projects",
                "INSERT INTO checklist_steps (id, project_id, checklist_id, phase, position, title, state, done) "
                "SELECT gen_random_uuid(), c.project_id, c.id, 'installation', v.n, v.state, v.state, "
                "v.state = 'complete' FROM project_checklists c, "
                "(VALUES (1, 'complete'), (2, 'awaiting_evidence'), (3, 'pending')) v(n, state)",
                "INSERT INTO checklist_steps (id, project_id, checklist_id, phase, position, title, state, done, "
                "skipped_at, skipped_by, skip_reason) SELECT gen_random_uuid(), c.project_id, c.id, 'installation', 4, "
                "'skipped', 'complete', true, now(), u.id, 'Not needed here' FROM project_checklists c, users u",
            ):
                await conn.execute(text(statement))
        await migrate(url, "0017")
        async with engine.connect() as conn:
            found = await conn.execute(
                text("SELECT title, review_status, attempt FROM checklist_steps ORDER BY position, project_id")
            )
            assert [tuple(r) for r in found.all()] == [
                *[("complete", "waiting", 1)] * 2,
                *[("awaiting_evidence", None, 1)] * 2,
                *[("pending", None, 1)] * 2,
                *[("skipped", "waiting", 1)] * 2,
            ]
            assert (await conn.execute(text("SELECT count(*) FROM notifications"))).scalar_one() == 0
            roles = await conn.execute(text("SELECT role_key FROM role_actions WHERE action = 'review_checklist'"))
            assert roles.scalars().all() == ["admin"]
        for wrong in (
            "review_status = NULL WHERE state = 'complete'",
            "review_status = 'approved' WHERE state = 'pending'",
        ):
            with pytest.raises(IntegrityError):
                async with engine.begin() as conn:
                    await conn.execute(text(f"UPDATE checklist_steps SET {wrong}"))  # noqa: S608 (fixed text)
        await migrate(url, "0016", down=True)
        assert not {"review_status", "attempt"} & await _step_columns(url)
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT to_regclass('public.checklist_reviews')"))).scalar_one() is None
            assert (await conn.execute(text("SELECT count(*) FROM checklist_steps"))).scalar_one() == 8
        await engine.dispose()
        await migrate(url)
