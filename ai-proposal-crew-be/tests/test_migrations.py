"""The Alembic migrations build the same schema as the models, and upgrade older databases."""

from uuid import uuid4

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.database import Base, engine, init_database
from tests.conftest import reset_database


def _schema_differences(sync_connection):
    context = MigrationContext.configure(sync_connection, opts={"compare_type": True})
    return compare_metadata(context, Base.metadata)


async def test_migrations_match_the_models() -> None:
    async with engine.connect() as connection:
        differences = await connection.run_sync(_schema_differences)
    assert differences == []


async def test_running_migrations_twice_is_harmless() -> None:
    await init_database()
    async with engine.connect() as connection:
        version = (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
    assert version == "0002_runs_and_integrity"


async def _create_legacy_schema(with_user_id: bool) -> None:
    """Tables as `create_all` made them before migrations existed."""
    await reset_database()
    user_column = "user_id CHAR(32)," if with_user_id else ""
    async with engine.begin() as connection:
        if engine.dialect.name == "postgresql":
            user_column = user_column.replace("CHAR(32)", "UUID")
        uuid_type = "UUID" if engine.dialect.name == "postgresql" else "CHAR(32)"
        timestamp = "TIMESTAMP WITH TIME ZONE" if engine.dialect.name == "postgresql" else "DATETIME"
        json_type = "JSON"
        if with_user_id:
            await connection.execute(
                text(
                    f"CREATE TABLE users (id {uuid_type} NOT NULL PRIMARY KEY, email VARCHAR(320) NOT NULL, "
                    f"full_name VARCHAR(160) NOT NULL, password_hash VARCHAR(255) NOT NULL, "
                    f"created_at {timestamp} NOT NULL)"
                )
            )
            await connection.execute(text("CREATE UNIQUE INDEX ix_users_email ON users (email)"))
        await connection.execute(
            text(
                f"CREATE TABLE proposals (id {uuid_type} NOT NULL PRIMARY KEY, {user_column} "
                "title VARCHAR(180) NOT NULL, client_name VARCHAR(160) NOT NULL, "
                "company_name VARCHAR(160) NOT NULL, language VARCHAR(30) NOT NULL, client_brief TEXT NOT NULL, "
                "service_description TEXT NOT NULL, budget VARCHAR(120) NOT NULL, timeline VARCHAR(120) NOT NULL, "
                "constraints TEXT NOT NULL, status VARCHAR(30) NOT NULL, current_stage VARCHAR(120) NOT NULL, "
                f"requirements_analysis {json_type}, solution_plan {json_type}, risk_review {json_type}, "
                f"final_markdown TEXT, error_message TEXT, created_at {timestamp} NOT NULL, "
                f"updated_at {timestamp} NOT NULL)"
            )
        )
        await connection.execute(text("CREATE INDEX ix_proposals_status ON proposals (status)"))


def _insert_proposal(owner) -> str:
    owner_value = "NULL" if owner is None else f"'{owner}'"
    return (
        "INSERT INTO proposals (id, user_id, title, client_name, company_name, language, client_brief, "
        "service_description, budget, timeline, constraints, status, current_stage, created_at, updated_at) "
        f"VALUES ('{uuid4().hex}', {owner_value}, 'Old', 'Client', 'Us', 'English', 'brief', 'services', '', '', '', "
        "'completed', 'done', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
    )


async def test_upgrades_a_database_from_before_accounts() -> None:
    await _create_legacy_schema(with_user_id=False)
    await init_database()
    async with engine.connect() as connection:
        columns = await connection.run_sync(lambda sync: {c["name"] for c in inspect(sync).get_columns("proposals")})
        differences = await connection.run_sync(_schema_differences)
    assert {"user_id", "current_step"} <= columns
    assert differences == []


async def test_upgrade_clears_owners_that_no_longer_exist() -> None:
    if engine.dialect.name != "sqlite":
        return  # the raw legacy inserts below use SQLite's UUID storage
    await _create_legacy_schema(with_user_id=True)
    async with engine.begin() as connection:
        await connection.execute(text(_insert_proposal(uuid4().hex)))
        await connection.execute(text(_insert_proposal(None)))
    await init_database()
    async with engine.connect() as connection:
        owners = (await connection.execute(text("SELECT user_id FROM proposals"))).scalars().all()
        differences = await connection.run_sync(_schema_differences)
    assert owners == [None, None]
    assert differences == []
