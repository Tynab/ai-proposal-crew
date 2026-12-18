from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Proposal, utc_now
from ..schemas import ProposalCreate

ACTIVE_STATUSES = ("queued", "running")


class ProposalRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, payload: ProposalCreate, user_id: UUID) -> Proposal:
        proposal = Proposal(user_id=user_id, **payload.model_dump(exclude={"auto_run"}))
        if payload.auto_run:
            proposal.status = "queued"
            proposal.current_stage = "Đang chờ xử lý"
        else:
            proposal.status = "draft"
            proposal.current_stage = "Chưa chạy Crew"
        self.session.add(proposal)
        await self.session.commit()
        await self.session.refresh(proposal)
        return proposal

    async def get(self, proposal_id: UUID) -> Proposal | None:
        return await self.session.get(Proposal, proposal_id)

    async def get_for_user(self, proposal_id: UUID, user_id: UUID) -> Proposal | None:
        query = select(Proposal).where(Proposal.id == proposal_id, Proposal.user_id == user_id)
        return await self.session.scalar(query)

    async def list_recent(self, user_id: UUID, limit: int = 50) -> list[Proposal]:
        query = select(Proposal).where(Proposal.user_id == user_id).order_by(Proposal.created_at.desc()).limit(limit)
        return list((await self.session.scalars(query)).all())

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
                error_message=None,
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
        return (result.rowcount or 0) == 1

    async def start_run(self, proposal_id: UUID) -> bool:
        """Atomically move a queued proposal to running, so one job runs per queue entry."""
        result = await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id, Proposal.status == "queued")
            .values(
                status="running",
                current_stage="Crew đang phân tích và soạn proposal",
                error_message=None,
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
        return (result.rowcount or 0) == 1

    async def mark_completed(
        self,
        proposal: Proposal,
        *,
        requirements_analysis: dict,
        solution_plan: dict,
        risk_review: dict,
        final_markdown: str,
    ) -> Proposal:
        proposal.status = "completed"
        proposal.current_stage = "Proposal đã sẵn sàng"
        proposal.requirements_analysis = requirements_analysis
        proposal.solution_plan = solution_plan
        proposal.risk_review = risk_review
        proposal.final_markdown = final_markdown
        proposal.error_message = None
        await self.session.commit()
        await self.session.refresh(proposal)
        return proposal

    async def mark_failed(self, proposal_id: UUID, message: str) -> None:
        await self.session.rollback()
        await self.session.execute(
            update(Proposal)
            .where(Proposal.id == proposal_id)
            .values(
                status="failed",
                current_stage="Crew gặp lỗi",
                error_message=message[:4000],
                updated_at=utc_now(),
            )
        )
        await self.session.commit()
