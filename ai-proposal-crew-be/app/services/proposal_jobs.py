import asyncio
import logging
import re
from uuid import UUID
from weakref import WeakKeyDictionary

from ..config import settings
from ..database import SessionFactory
from ..repositories.proposals import ProposalRepository
from ..schemas import ProposalCreate
from .errors import ProposalGenerationError
from .proposal_crew import generate_proposal

logger = logging.getLogger(__name__)

_SECRET_PATTERN = re.compile(r"(sk-[A-Za-z0-9_\-]{4})[A-Za-z0-9_\-*]+")
_job_slots: "WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = WeakKeyDictionary()


def _slots() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    semaphore = _job_slots.get(loop)
    if semaphore is None:
        semaphore = asyncio.Semaphore(settings.max_concurrent_jobs)
        _job_slots[loop] = semaphore
    return semaphore


def public_error_message(exc: Exception) -> str:
    """Message shown to the user: never a raw API key, always short."""
    if isinstance(exc, ProposalGenerationError):
        message = str(exc)
    else:
        detail = str(exc).strip() or "không có mô tả"
        message = f"Crew gặp lỗi ({type(exc).__name__}): {detail}"
    return _SECRET_PATTERN.sub(r"\1…", message)[:1000]


async def run_proposal_job(proposal_id: UUID) -> None:
    async with _slots(), SessionFactory() as session:
        repository = ProposalRepository(session)
        if not await repository.start_run(proposal_id):
            return
        try:
            proposal = await repository.get(proposal_id)
            if proposal is None:
                return
            payload = ProposalCreate(
                title=proposal.title,
                client_name=proposal.client_name,
                company_name=proposal.company_name,
                client_brief=proposal.client_brief,
                service_description=proposal.service_description,
                budget=proposal.budget,
                timeline=proposal.timeline,
                constraints=proposal.constraints,
                language=proposal.language,
                auto_run=False,
            )
            result = await asyncio.to_thread(generate_proposal, payload)
            await repository.mark_completed(
                proposal,
                requirements_analysis=result.requirements_analysis.model_dump(),
                solution_plan=result.solution_plan.model_dump(),
                risk_review=result.risk_review.model_dump(),
                final_markdown=result.final_markdown,
            )
        except Exception as exc:
            logger.exception("Proposal job %s failed", proposal_id)
            await repository.mark_failed(proposal_id, public_error_message(exc))
