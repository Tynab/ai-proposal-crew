"""Alembic environment.

The app runs `upgrade head` itself at startup (see app/database.py), passing its own
connection. From the command line (`alembic revision --autogenerate`, `alembic upgrade head`)
this file opens a connection from the same settings the app uses.
"""

import asyncio

from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine

from app import models  # noqa: F401  (registers the tables on Base.metadata)
from app.config import settings
from app.database import Base

target_metadata = Base.metadata


def run_with_connection(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_from_settings() -> None:
    engine = create_async_engine(settings.sqlalchemy_url)
    async with engine.connect() as connection:
        await connection.run_sync(run_with_connection)
        await connection.commit()
    await engine.dispose()


if context.is_offline_mode():
    raise SystemExit("Offline (--sql) migrations are not supported; run against a database.")

provided = context.config.attributes.get("connection")
if provided is not None:
    run_with_connection(provided)
else:
    asyncio.run(run_from_settings())
