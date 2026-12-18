from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import settings


class Base(DeclarativeBase):
    pass


MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"
# Any constant works; it only has to be the same for every process sharing the database.
_MIGRATION_LOCK_ID = 721_404_118

# Each running job holds one connection only for short reads/writes, so the pool must cover
# HTTP traffic plus a few job bookkeeping connections.
_pool_options = (
    {}
    if str(settings.sqlalchemy_url).startswith("sqlite")
    else {"pool_size": 5 + settings.max_concurrent_jobs, "max_overflow": 10}
)
engine = create_async_engine(settings.sqlalchemy_url, pool_pre_ping=True, **_pool_options)
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

INTERRUPTED_MESSAGE = "Crew đã dừng giữa chừng (máy chủ khởi động lại hoặc mất kết nối). Bấm Chạy lại để thử lần nữa."


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session


def _upgrade_to_head(sync_connection) -> None:
    from alembic import command
    from alembic.config import Config

    if sync_connection.dialect.name == "postgresql":
        # Several processes starting at once must not migrate at the same time.
        sync_connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _MIGRATION_LOCK_ID})
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["connection"] = sync_connection
    command.upgrade(config, "head")


async def init_database() -> None:
    """Bring the schema up to date with the Alembic migrations."""
    from . import models  # noqa: F401

    async with engine.begin() as connection:
        await connection.run_sync(_upgrade_to_head)


async def fail_stale_jobs() -> int:
    """Fail running jobs whose worker stopped sending heartbeats (crash, restart, lost connection).

    Live jobs refresh updated_at every JOB_HEARTBEAT_SECONDS, so another API process starting up
    does not touch them.
    """
    from .models import Proposal, utc_now

    cutoff = utc_now() - timedelta(seconds=settings.job_stale_seconds)
    async with SessionFactory() as session:
        result = await session.execute(
            update(Proposal)
            .where(Proposal.status == "running", Proposal.updated_at < cutoff)
            .values(
                status="failed",
                current_stage="Bị gián đoạn",
                error_message=INTERRUPTED_MESSAGE,
                updated_at=utc_now(),
            )
        )
        await session.commit()
        return result.rowcount or 0


async def queued_job_ids(queued_before_seconds: int = 0) -> list[UUID]:
    """Proposals waiting to run for at least the given time, oldest first."""
    from .models import Proposal, utc_now

    cutoff = utc_now() - timedelta(seconds=queued_before_seconds)
    async with SessionFactory() as session:
        rows = await session.scalars(
            select(Proposal.id)
            .where(Proposal.status == "queued", Proposal.updated_at <= cutoff)
            .order_by(Proposal.updated_at)
        )
        return list(rows.all())


async def database_is_reachable() -> bool:
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def close_database() -> None:
    await engine.dispose()
