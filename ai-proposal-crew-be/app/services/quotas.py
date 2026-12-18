from datetime import timedelta
from uuid import UUID

from fastapi import HTTPException, status

from ..config import settings
from ..models import utc_now
from ..repositories.proposals import ProposalRepository


async def ensure_can_queue(repository: ProposalRepository, user_id: UUID) -> None:
    """Refuse a new Crew run when it would exceed the per-user or system-wide limits.

    Each run costs OpenAI tokens, so these limits cap spend and keep one account from
    filling the shared queue. Call before the write that queues the run, in the same session.
    """
    await repository.lock_user(user_id)

    active = await repository.count_active_for_user(user_id)
    if active >= settings.max_active_jobs_per_user:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(f"Bạn đang có {active} proposal chờ hoặc đang chạy. Hãy đợi một proposal xong rồi chạy tiếp."),
            headers={"Retry-After": "30"},
        )

    runs = await repository.count_runs_since(user_id, utc_now() - timedelta(days=1))
    if runs >= settings.max_runs_per_user_per_day:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Bạn đã chạy Crew {runs} lần trong 24 giờ qua, đạt giới hạn. Vui lòng thử lại sau.",
            headers={"Retry-After": "3600"},
        )

    if await repository.count_queued_total() >= settings.max_queued_jobs:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Hệ thống đang có quá nhiều proposal chờ xử lý. Vui lòng thử lại sau ít phút.",
            headers={"Retry-After": "60"},
        )
