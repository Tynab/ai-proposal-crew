from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from ...config import settings
from ...database import get_session
from ...models import User
from ...repositories.proposals import ProposalRepository
from ...schemas import ProposalCreate, ProposalRead, ProposalStats, ProposalSummary
from ...services.proposal_jobs import run_proposal_job
from ...services.quotas import ensure_can_queue
from ..dependencies import get_current_user

router = APIRouter(prefix="/proposals", tags=["proposals"])


@router.post("", response_model=ProposalRead, status_code=status.HTTP_201_CREATED)
async def create_proposal(
    payload: ProposalCreate,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ProposalRead:
    repository = ProposalRepository(session)
    if payload.auto_run:
        await ensure_can_queue(repository, current_user.id)
    proposal = await repository.create(payload, current_user.id)
    if payload.auto_run:
        background_tasks.add_task(run_proposal_job, proposal.id)
    return ProposalRead.model_validate(proposal)


@router.get("", response_model=list[ProposalSummary])
async def list_proposals(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=100_000),
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> list[ProposalSummary]:
    proposals = await ProposalRepository(session).list_recent(
        current_user.id, min(limit, settings.max_recent_proposals), offset
    )
    return [ProposalSummary.model_validate(item) for item in proposals]


@router.get("/stats", response_model=ProposalStats)
async def proposal_stats(
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ProposalStats:
    counts = await ProposalRepository(session).count_by_status(current_user.id)
    return ProposalStats(total=sum(counts.values()), **counts)


@router.get("/{proposal_id}", response_model=ProposalRead)
async def get_proposal(
    proposal_id: UUID,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ProposalRead:
    proposal = await ProposalRepository(session).get_for_user(proposal_id, current_user.id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Proposal không tồn tại.")
    return ProposalRead.model_validate(proposal)


@router.post("/{proposal_id}/run", response_model=ProposalRead, status_code=status.HTTP_202_ACCEPTED)
async def run_proposal(
    proposal_id: UUID,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    current_user: User = Depends(get_current_user),
) -> ProposalRead:
    """Run a draft proposal, or run a completed/failed one again."""
    repository = ProposalRepository(session)
    proposal = await repository.get_for_user(proposal_id, current_user.id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Proposal không tồn tại.")
    if proposal.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Proposal đang được xử lý.")
    await ensure_can_queue(repository, current_user.id)
    if not await repository.queue_for_run(proposal_id, current_user.id):
        raise HTTPException(status_code=409, detail="Proposal đang được xử lý.")
    await session.refresh(proposal)
    background_tasks.add_task(run_proposal_job, proposal.id)
    return ProposalRead.model_validate(proposal)
