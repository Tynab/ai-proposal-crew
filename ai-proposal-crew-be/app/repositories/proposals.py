from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Proposal, ProposalRun, User, utc_now
from ..schemas import ProposalCreate

ACTIVE_STATUSES = ("queued", "running")


class ProposalRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # Reads -----------------------------------------------------------------

    async def get(self, proposal_id: UUID) -> Proposal | None:
        return await self.session.get(Proposal, proposal_id)

    async def get_for_user(self, proposal_id: UUID, user_id: UUID) -> Proposal | None:
        query = select(Proposal).where(Proposal.id == proposal_id, Proposal.user_id == user_id)
        return await self.session.scalar(query)

    async def list_recent(self, user_id: UUID, limit: int = 50, offset: int = 0) -> list[Proposal]:
        query = (
            select(Proposal)
            .where(Proposal.user_id == user_id)
            .order_by(Proposal.created_at.desc(), Proposal.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list((await self.session.scalars(query)).all())

    async def count_by_status(self, user_id: UUID) -> dict[str, int]:
        rows = await self.session.execute(
            select(Proposal.status, func.count()).where(Proposal.user_id == user_id).group_by(Proposal.status)
        )
        return {status: count for status, count in rows.all()}

    # Limits ----------------------------------------------------------------

    async def lock_user(self, user_id: UUID) -> None:
        """Serialise quota checks for one user (row lock on PostgreSQL; SQLite writes are serial)."""
        await self.session.execute(select(User.id).where(User.id == user_id).with_for_update())

    async def count_active_for_user(self, user_id: UUID) -> int:
        query = select(func.count()).where(Proposal.user_id == user_id, Proposal.status.in_(ACTIVE_STATUSES))
        return int(await self.session.scalar(query) or 0)

    async def count_queued_total(self) -> int:
        query = select(func.count()).where(Proposal.status.in_(ACTIVE_STATUSES))
        return int(await self.session.scalar(query) or 0)

    async def count_runs_since(self, user_id: UUID, since: datetime) -> int:
        query = select(func.count()).where(ProposalRun.user_id == user_id, ProposalRun.created_at >= since)
        return int(await self.session.scalar(query) or 0)

    # Writes ----------------------------------------------------------------

    async def create(self, payload: ProposalCreate, user_id: UUID) -> Proposal:
        proposal = Proposal(user_id=user_id, **payload.model_dump(exclude={"auto_run"}))
        if payload.auto_run:
            proposal.status = "queued"
            proposal.current_stage = "Đang chờ xử lý"
        else:
            proposal.status = "draft"
            proposal.current_stage = "Chưa chạy Crew"
        self.session.add(proposal)
        await self.session.flush()
        if payload.auto_run:
            self.session.add(ProposalRun(user_id=user_id, proposal_id=proposal.id))
        await self.session.commit()
        await self.session.refresh(proposal)
        return proposal

    async def queue_for_run(self, proposal_id: UUID, user_id: UUID) -> bool:
        """Atomically move an idle proposal to queued. False if it is already queued or running."""
        result = await self.session.execute(
            update(Proposal)
            .where(
                Proposal.id == proposal_id,
                Proposal.user_id == user_id,
                Proposal.status.not_in(ACTIVE_STATUSES),
            )
            .values(
                status="queued",
                current_stage="Đang chờ chạy lại",
                current_step=0,
                error_message=None,
                updated_at=utc_now(),
            )
        )
        queued = (result.rowcount or 0) == 1
        if queued:
            self.session.add(ProposalRun(user_id=user_id, proposal_id=proposal_id))
        await self.session.commit()
        return queued

    async def start_run(self, proposal_id: UUID) -> bool:
        """Atomically move a queued proposal to running, so one job runs per queue entry."""
        result = await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status == "queued")
            .values(
                status="running",
                current_stage="Requirements Analyst đang phân tích brief",
                current_step=0,
                error_message=None,
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
        return (result.rowcount or 0) == 1

    async def heartbeat(self, proposal_id: UUID) -> None:
        await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status == "running")
            .values(updated_at=utc_now())
        )
        await self.session.commit()

    async def set_progress(self, proposal_id: UUID, step: int, stage: str) -> None:
        await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status == "running")
            .values(current_step=step, current_stage=stage[:120], updated_at=utc_now())
        )
        await self.session.commit()

    async def mark_completed(
        self,
        proposal_id: UUID,
        *,
        requirements_analysis: dict,
        solution_plan: dict,
        risk_review: dict,
        final_markdown: str,
    ) -> bool:
        """Store the result only if this run still owns the row (it was not failed meanwhile)."""
        result = await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status == "running")
            .values(
                status="completed",
                current_stage="Proposal đã sẵn sàng",
                current_step=4,
                requirements_analysis=requirements_analysis,
                solution_plan=solution_plan,
                risk_review=risk_review,
                final_markdown=final_markdown,
                error_message=None,
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
        return (result.rowcount or 0) == 1

    async def mark_failed(self, proposal_id: UUID, message: str) -> None:
        await self.session.rollback()
        await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status.in_(ACTIVE_STATUSES))
            .values(
                status="failed",
                current_stage="Crew gặp lỗi",
                error_message=message[:4000],
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
