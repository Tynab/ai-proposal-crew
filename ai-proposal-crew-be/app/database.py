from collections.abc import AsyncIterator

from sqlalchemy import inspect, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings


class Base(DeclarativeBase):
    pass


engine = create_async_engine(settings.sqlalchemy_url, pool_pre_ping=True)
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

INTERRUPTED_MESSAGE = "Máy chủ đã khởi động lại khi Crew đang xử lý proposal này. Bấm Chạy lại để thử lần nữa."


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session


async def init_database() -> None:
    from . import models  # noqa: F401

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
        # Databases created before accounts existed have no proposals.user_id column.
        columns = await connection.run_sync(
            lambda sync_connection: {column["name"] for column in inspect(sync_connection).get_columns("proposals")}
        )
        if "user_id" not in columns:
            column_type = "UUID" if engine.dialect.name == "postgresql" else "CHAR(32)"
            await connection.execute(text(f"ALTER TABLE proposals ADD COLUMN user_id {column_type}"))
        await connection.execute(text("CREATE INDEX IF NOT EXISTS ix_proposals_user_id ON proposals (user_id)"))


async def fail_interrupted_jobs() -> int:
    """Mark jobs left queued/running by a previous process as failed so they can be retried.

    Jobs run inside the API process, so this assumes a single API process (one uvicorn worker).
    """
    from .models import Proposal

    async with SessionFactory() as session:
        result = await session.execute(
            update(Proposal)
            .where(Proposal.status.in_(("queued", "running")))
            .values(
                status="failed",
                current_stage="Bị gián đoạn",
                error_message=INTERRUPTED_MESSAGE,
            )
        )
        await session.commit()
        return result.rowcount or 0


async def database_is_reachable() -> bool:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def close_database() -> None:
    await engine.dispose()
