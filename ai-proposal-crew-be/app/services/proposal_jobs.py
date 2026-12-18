"""Run Crew jobs inside the API process.

A job holds a database connection only for short reads and writes, never while the agents
work. While it runs it refreshes `updated_at` (a heartbeat); `job_watchdog` fails jobs whose
heartbeat stopped and resumes queued jobs that nobody is handling, so no row stays stuck.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from contextlib import suppress
from uuid import UUID

from ..concurrency import loop_semaphore
from ..config import settings
from ..database import SessionFactory, fail_stale_jobs, queued_job_ids
from ..repositories.proposals import ProposalRepository
from ..schemas import CrewInput
from .errors import ProposalGenerationError
from .proposal_crew import STEP_STAGES, generate_proposal

logger = logging.getLogger(__name__)

_SECRET_PATTERN = re.compile(r"(sk-[A-Za-z0-9_\-]{4})[A-Za-z0-9_\-*]+")
TIMEOUT_MESSAGE = "Crew chạy quá thời gian cho phép và đã bị dừng. Bấm Chạy lại để thử lần nữa."
QUEUE_GRACE_SECONDS = 10
PROGRESS_WRITE_TIMEOUT_SECONDS = 10
GENERIC_MESSAGE = "Crew gặp lỗi không mong muốn. Chi tiết nằm trong log của backend."

# Proposals this process has accepted (waiting for a slot or running).
_pending: set[UUID] = set()
_background: set[asyncio.Task] = set()


def _slots() -> asyncio.Semaphore:
    return loop_semaphore("crew-jobs", settings.max_concurrent_jobs)


def public_error_message(exc: BaseException) -> str:
    """Message shown to the user. Raw exception text stays in the logs."""
    if isinstance(exc, ProposalGenerationError):
        message = str(exc)
    elif isinstance(exc, TimeoutError):
        message = TIMEOUT_MESSAGE
    else:
        name = type(exc).__name__
        if "Authentication" in name or "PermissionDenied" in name:
            message = "OpenAI từ chối API key. Kiểm tra OPENAI_API_KEY ở backend."
        elif "RateLimit" in name:
            message = "OpenAI đang giới hạn tần suất hoặc tài khoản đã hết hạn mức. Vui lòng thử lại sau."
        elif "Timeout" in name:
            message = "OpenAI phản hồi quá chậm. Vui lòng thử lại."
        elif "APIConnection" in name or "ServiceUnavailable" in name:
            message = "Không kết nối được tới OpenAI. Vui lòng thử lại sau."
        elif "ContextWindow" in name:
            message = "Nội dung quá dài so với giới hạn của mô hình. Hãy rút gọn brief."
        else:
            message = GENERIC_MESSAGE
    return _SECRET_PATTERN.sub(r"\1…", message)[:1000]


async def _write(action: Callable[[ProposalRepository], object]) -> object:
    async with SessionFactory() as session:
        return await action(ProposalRepository(session))


async def _fail(proposal_id: UUID, message: str) -> None:
    try:
        await _write(lambda repository: repository.mark_failed(proposal_id, message))
    except Exception:
        # The watchdog fails the row once its heartbeat is stale.
        logger.exception("Could not mark proposal %s as failed", proposal_id)


async def _heartbeat(proposal_id: UUID) -> None:
    while True:
        await asyncio.sleep(settings.job_heartbeat_seconds)
        try:
            await _write(lambda repository: repository.heartbeat(proposal_id))
        except Exception:
            logger.warning("Heartbeat for proposal %s failed", proposal_id, exc_info=True)


def _progress_reporter(proposal_id: UUID, loop: asyncio.AbstractEventLoop) -> Callable[[int], None]:
    """Called from the Crew thread after each agent finishes; records progress before the next agent starts.

    Waiting (briefly) keeps the steps in order and stops a late write from landing after the job ended.
    A failed or slow write is logged and never stops the Crew.
    """

    def report(step: int) -> None:
        stage = STEP_STAGES.get(step, STEP_STAGES[len(STEP_STAGES) - 1])
        future = asyncio.run_coroutine_threadsafe(
            _write(lambda repository: repository.set_progress(proposal_id, step, stage)), loop
        )
        try:
            future.result(timeout=PROGRESS_WRITE_TIMEOUT_SECONDS)
        except Exception:  # noqa: BLE001 - progress is best effort
            future.cancel()
            logger.warning("Could not record progress for proposal job %s", proposal_id, exc_info=True)

    return report


async def run_proposal_job(proposal_id: UUID) -> None:
    if proposal_id in _pending:
        return
    _pending.add(proposal_id)
    try:
        async with _slots():
            await _run(proposal_id)
    except Exception:
        logger.exception("Proposal job %s crashed", proposal_id)
        await _fail(proposal_id, GENERIC_MESSAGE)
    finally:
        _pending.discard(proposal_id)


async def _run(proposal_id: UUID) -> None:
    async with SessionFactory() as session:
        repository = ProposalRepository(session)
        if not await repository.start_run(proposal_id):
            return
        proposal = await repository.get(proposal_id)
        payload = CrewInput.from_row(proposal) if proposal is not None else None
    if payload is None:
        return

    report = _progress_reporter(proposal_id, asyncio.get_running_loop())
    work = asyncio.ensure_future(asyncio.to_thread(generate_proposal, payload, report))
    heartbeat = asyncio.create_task(_heartbeat(proposal_id))
    try:
        result = await asyncio.wait_for(asyncio.shield(work), timeout=settings.job_timeout_seconds)
    except TimeoutError:
        logger.error("Proposal job %s timed out after %ss", proposal_id, settings.job_timeout_seconds)
        await _fail(proposal_id, TIMEOUT_MESSAGE)
        # A thread cannot be cancelled: keep the slot until it really stops, so the concurrency limit holds.
        with suppress(BaseException):
            await work
        return
    except Exception as exc:
        logger.exception("Proposal job %s failed", proposal_id)
        await _fail(proposal_id, public_error_message(exc))
        return
    finally:
        heartbeat.cancel()

    try:
        stored = await _write(
            lambda repository: repository.mark_completed(
                proposal_id,
                requirements_analysis=result.requirements_analysis.model_dump(),
                solution_plan=result.solution_plan.model_dump(),
                risk_review=result.risk_review.model_dump(),
                final_markdown=result.final_markdown,
            )
        )
    except Exception as exc:
        logger.exception("Could not store the result of proposal %s", proposal_id)
        await _fail(proposal_id, public_error_message(exc))
        return
    if not stored:
        logger.warning("Proposal %s was no longer running when its result arrived; result discarded", proposal_id)


def schedule_job(proposal_id: UUID) -> None:
    """Start a job outside a request (startup and watchdog)."""
    task = asyncio.create_task(run_proposal_job(proposal_id))
    _background.add(task)
    task.add_done_callback(_background.discard)


async def recover_jobs() -> tuple[int, int]:
    """Fail running jobs that lost their worker and resume queued jobs nobody is handling.

    Returns (failed, resumed). Safe with several processes: a job starts only if it moves
    queued -> running atomically, and a live job's heartbeat keeps it from being failed.
    """
    failed = await fail_stale_jobs()
    resumed = 0
    # The grace period leaves a just-queued row to the request that queued it.
    for proposal_id in await queued_job_ids(queued_before_seconds=QUEUE_GRACE_SECONDS):
        if proposal_id not in _pending:
            schedule_job(proposal_id)
            resumed += 1
    return failed, resumed


async def job_watchdog() -> None:
    while True:
        await asyncio.sleep(settings.job_heartbeat_seconds)
        try:
            failed, resumed = await recover_jobs()
            if failed or resumed:
                logger.warning("Job watchdog: failed %s stale job(s), resumed %s queued job(s)", failed, resumed)
        except Exception:
            logger.warning("Job watchdog run failed", exc_info=True)
