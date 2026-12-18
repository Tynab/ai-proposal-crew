"""Crew job lifecycle: limits, progress, timeouts, recovery and database use."""

import asyncio
import time
from datetime import timedelta
from unittest.mock import patch
from uuid import UUID

import pytest
from sqlalchemy import update

from app.config import settings
from app.database import SessionFactory, engine
from app.models import Proposal, utc_now
from app.repositories.proposals import ProposalRepository
from app.services import proposal_jobs
from app.services.proposal_crew import STEP_STAGES
from app.services.proposal_jobs import TIMEOUT_MESSAGE, recover_jobs, run_proposal_job
from tests.conftest import register
from tests.test_proposals import PAYLOAD, create, fake_result

GENERATE = "app.services.proposal_jobs.generate_proposal"


async def proposal(proposal_id: str) -> Proposal:
    async with SessionFactory() as session:
        return await session.get(Proposal, UUID(proposal_id))


async def set_row(proposal_id: str, **values) -> None:
    async with SessionFactory() as session:
        await session.execute(update(Proposal).where(Proposal.id == UUID(proposal_id)).values(**values))
        await session.commit()


# Limits ----------------------------------------------------------------------


async def test_user_cannot_queue_more_than_the_active_job_limit(client, auth_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_active_jobs_per_user", 2)
    first = await create(client, auth_headers, auto_run=False)
    second = await create(client, auth_headers, auto_run=False)
    for item in (first, second):
        await set_row(item["id"], status="running")

    response = await client.post("/api/v1/proposals", json=PAYLOAD, headers=auth_headers)
    assert response.status_code == 429
    assert "đang có 2 proposal" in response.json()["detail"]
    # Drafts cost nothing and stay allowed.
    draft = await client.post("/api/v1/proposals", json=PAYLOAD | {"auto_run": False}, headers=auth_headers)
    assert draft.status_code == 201

    other = await register(client, email="other@example.com")
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    with patch(GENERATE, return_value=fake_result()):
        assert (await client.post("/api/v1/proposals", json=PAYLOAD, headers=other_headers)).status_code == 201


async def test_daily_run_limit_counts_reruns(client, auth_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_runs_per_user_per_day", 2)
    with patch(GENERATE, return_value=fake_result()):
        created = await create(client, auth_headers)
        assert (await client.post(f"/api/v1/proposals/{created['id']}/run", headers=auth_headers)).status_code == 202
        third = await client.post(f"/api/v1/proposals/{created['id']}/run", headers=auth_headers)
    assert third.status_code == 429
    assert "24 giờ" in third.json()["detail"]
    assert (await proposal(created["id"])).status == "completed"


async def test_system_wide_queue_limit(client, auth_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "max_queued_jobs", 1)
    other = await register(client, email="other@example.com")
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    busy = await create(client, other_headers, auto_run=False)
    await set_row(busy["id"], status="queued")

    response = await client.post("/api/v1/proposals", json=PAYLOAD, headers=auth_headers)
    assert response.status_code == 503


# Running a job ---------------------------------------------------------------


async def test_job_does_not_hold_a_database_connection_while_the_crew_works(client, auth_headers) -> None:
    checked_out: list[int] = []

    def generate(payload, report):
        checked_out.append(engine.pool.checkedout())
        return fake_result()

    created = await create(client, auth_headers, auto_run=False)
    await set_row(created["id"], status="queued")
    with patch(GENERATE, side_effect=generate):
        await run_proposal_job(UUID(created["id"]))
    assert (await proposal(created["id"])).status == "completed"
    assert checked_out == [0]


async def test_job_records_progress_after_each_agent(client, auth_headers) -> None:
    def generate(payload, report):
        report(1)
        report(2)
        raise RuntimeError("model failed on step 3")

    with patch(GENERATE, side_effect=generate):
        created = await create(client, auth_headers)
    row = await proposal(created["id"])
    assert row.status == "failed"
    assert row.current_step == 2
    assert row.current_stage == "Crew gặp lỗi"

    async with SessionFactory() as session:
        await set_row(created["id"], status="running")
        await ProposalRepository(session).set_progress(UUID(created["id"]), 3, STEP_STAGES[3])
    assert (await proposal(created["id"])).current_stage == STEP_STAGES[3]


async def test_job_is_failed_when_it_runs_too_long(client, auth_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "job_timeout_seconds", 0.2)
    finished = []

    def slow(payload, report):
        time.sleep(0.6)
        finished.append(True)
        return fake_result()

    with patch(GENERATE, side_effect=slow):
        created = await create(client, auth_headers)
    row = await proposal(created["id"])
    assert row.status == "failed"
    assert row.error_message == TIMEOUT_MESSAGE
    # The slot is released only after the thread really stopped, and its late result is discarded.
    assert finished == [True]


async def test_late_result_does_not_overwrite_a_failed_run(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    async with SessionFactory() as session:
        stored = await ProposalRepository(session).mark_completed(
            UUID(created["id"]),
            requirements_analysis={},
            solution_plan={},
            risk_review={},
            final_markdown="# Late",
        )
    assert stored is False
    assert (await proposal(created["id"])).status == "draft"


async def test_database_error_when_starting_still_fails_the_job(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    await set_row(created["id"], status="queued")
    with patch.object(ProposalRepository, "start_run", side_effect=RuntimeError("connection lost")):
        await run_proposal_job(UUID(created["id"]))
    row = await proposal(created["id"])
    assert row.status == "failed"
    assert "connection lost" not in row.error_message


async def test_rows_saved_under_older_rules_still_run(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    await set_row(created["id"], status="queued", title="x", client_brief="ngắn")
    with patch(GENERATE, return_value=fake_result()) as generate:
        await run_proposal_job(UUID(created["id"]))
    assert generate.call_args.args[0].title == "x"
    assert (await proposal(created["id"])).status == "completed"


async def test_running_job_sends_heartbeats(client, auth_headers, monkeypatch) -> None:
    monkeypatch.setattr(settings, "job_heartbeat_seconds", 0.05)
    created = await create(client, auth_headers, auto_run=False)
    old = utc_now() - timedelta(hours=1)
    await set_row(created["id"], status="queued", updated_at=old)

    def slow(payload, report):
        time.sleep(0.4)
        return fake_result()

    seen = []

    async def watch() -> None:
        await asyncio.sleep(0.25)
        seen.append((await proposal(created["id"])).updated_at)

    with patch(GENERATE, side_effect=slow):
        await asyncio.gather(run_proposal_job(UUID(created["id"])), watch())
    assert seen[0].replace(tzinfo=None) > old.replace(tzinfo=None) + timedelta(minutes=59)


# Recovery --------------------------------------------------------------------


async def test_recovery_fails_dead_jobs_and_resumes_waiting_ones(client, auth_headers) -> None:
    long_ago = utc_now() - timedelta(hours=1)
    dead = await create(client, auth_headers, auto_run=False)
    alive = await create(client, auth_headers, auto_run=False)
    waiting = await create(client, auth_headers, auto_run=False)
    just_queued = await create(client, auth_headers, auto_run=False)
    await set_row(dead["id"], status="running", updated_at=long_ago)
    await set_row(alive["id"], status="running", updated_at=utc_now())
    await set_row(waiting["id"], status="queued", updated_at=long_ago)
    await set_row(just_queued["id"], status="queued", updated_at=utc_now())

    with patch.object(proposal_jobs, "schedule_job") as schedule:
        failed, resumed = await recover_jobs()

    assert (failed, resumed) == (1, 1)
    schedule.assert_called_once_with(UUID(waiting["id"]))
    assert (await proposal(dead["id"])).status == "failed"
    assert (await proposal(alive["id"])).status == "running"


async def test_recovery_skips_jobs_this_process_is_already_handling(client, auth_headers) -> None:
    waiting = await create(client, auth_headers, auto_run=False)
    await set_row(waiting["id"], status="queued", updated_at=utc_now() - timedelta(hours=1))
    proposal_jobs._pending.add(UUID(waiting["id"]))
    try:
        with patch.object(proposal_jobs, "schedule_job") as schedule:
            assert await recover_jobs() == (0, 0)
        schedule.assert_not_called()
    finally:
        proposal_jobs._pending.discard(UUID(waiting["id"]))


async def test_resumed_job_runs_to_completion(client, auth_headers) -> None:
    waiting = await create(client, auth_headers, auto_run=False)
    await set_row(waiting["id"], status="queued", updated_at=utc_now() - timedelta(hours=1))
    with patch(GENERATE, return_value=fake_result()):
        await recover_jobs()
        await asyncio.gather(*proposal_jobs._background)
    assert (await proposal(waiting["id"])).status == "completed"


# Listing ---------------------------------------------------------------------


async def test_list_pages_with_offset_and_stats_count_everything(client, auth_headers) -> None:
    for index in range(5):
        await create(client, auth_headers, title=f"Proposal số {index}", auto_run=False)
    page = (await client.get("/api/v1/proposals?limit=2&offset=2", headers=auth_headers)).json()
    assert [item["title"] for item in page] == ["Proposal số 2", "Proposal số 1"]

    created = (await client.get("/api/v1/proposals?limit=1", headers=auth_headers)).json()[0]
    await set_row(created["id"], status="completed")
    stats = (await client.get("/api/v1/proposals/stats", headers=auth_headers)).json()
    assert stats == {"total": 5, "draft": 4, "queued": 0, "running": 0, "completed": 1, "failed": 0}


@pytest.mark.parametrize("query", ["offset=-1", "limit=101"])
async def test_list_rejects_bad_paging(client, auth_headers, query: str) -> None:
    assert (await client.get(f"/api/v1/proposals?{query}", headers=auth_headers)).status_code == 422
