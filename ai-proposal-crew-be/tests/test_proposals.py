from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import select

from app.database import SessionFactory, fail_interrupted_jobs
from app.models import Proposal
from app.schemas import (
    ProposalGenerationResult,
    RequirementAnalysis,
    RiskItem,
    RiskReview,
    SolutionPlan,
)
from app.services.errors import ProposalGenerationError
from app.services.proposal_jobs import public_error_message, run_proposal_job
from tests.conftest import register

PAYLOAD = {
    "title": "CRM Transformation Proposal",
    "client_name": "Acme Retail",
    "company_name": "Nova Consulting",
    "client_brief": "Acme needs a unified CRM implementation for sales and support teams across three regions.",
    "service_description": "We provide discovery, solution design, implementation, migration, training, and support.",
}


def fake_result() -> ProposalGenerationResult:
    return ProposalGenerationResult(
        requirements_analysis=RequirementAnalysis(
            executive_need="Unified CRM",
            objectives=["One view"],
            mandatory_requirements=["SSO"],
            success_criteria=["Adoption"],
            stakeholders=["Sales"],
            assumptions=[],
            clarification_questions=[],
        ),
        solution_plan=SolutionPlan(
            solution_summary="Phased rollout",
            approach=["Discovery"],
            workstreams=[],
            milestones=[],
            team_roles=["PM"],
            assumptions=[],
            exclusions=[],
        ),
        risk_review=RiskReview(
            compliance_score=80,
            covered_requirements=["SSO"],
            gaps=[],
            risks=[RiskItem(risk="Data quality", impact="high", likelihood="medium", mitigation="Cleanse")],
            recommendations=[],
        ),
        final_markdown="# Proposal\n\nNội dung.",
    )


async def create(client, headers, **overrides):
    response = await client.post("/api/v1/proposals", json=PAYLOAD | overrides, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_runs_crew_and_completes(client, auth_headers) -> None:
    with patch("app.services.proposal_jobs.generate_proposal", return_value=fake_result()) as generate:
        created = await create(client, auth_headers)
    assert created["status"] == "queued"
    generate.assert_called_once()

    detail = await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)
    body = detail.json()
    assert body["status"] == "completed"
    assert body["final_markdown"].startswith("# Proposal")
    assert body["risk_review"]["compliance_score"] == 80
    assert body["error_message"] is None


async def test_create_without_auto_run_is_a_draft_that_can_run_later(client, auth_headers) -> None:
    with patch("app.services.proposal_jobs.generate_proposal", return_value=fake_result()) as generate:
        created = await create(client, auth_headers, auto_run=False)
        assert created["status"] == "draft"
        generate.assert_not_called()

        run = await client.post(f"/api/v1/proposals/{created['id']}/run", headers=auth_headers)
        assert run.status_code == 202
        assert run.json()["status"] == "queued"
    detail = await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)
    assert detail.json()["status"] == "completed"


async def test_run_rejects_proposal_already_in_progress(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    async with SessionFactory() as session:
        proposal = await session.get(Proposal, UUID(created["id"]))
        proposal.status = "running"
        await session.commit()
    response = await client.post(f"/api/v1/proposals/{created['id']}/run", headers=auth_headers)
    assert response.status_code == 409


async def test_failure_is_recorded_without_leaking_api_key(client, auth_headers) -> None:
    error = RuntimeError("Incorrect API key provided: sk-proj-abcdefghijklmnop1234")
    with patch("app.services.proposal_jobs.generate_proposal", side_effect=error):
        created = await create(client, auth_headers)
    body = (await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)).json()
    assert body["status"] == "failed"
    assert "RuntimeError" in body["error_message"]
    assert "abcdefghijklmnop1234" not in body["error_message"]


async def test_missing_openai_key_fails_with_clear_message(client, auth_headers) -> None:
    created = await create(client, auth_headers)
    body = (await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)).json()
    assert body["status"] == "failed"
    assert body["error_message"] == "OPENAI_API_KEY chưa được cấu hình ở backend."


async def test_failed_proposal_can_be_retried(client, auth_headers) -> None:
    with patch("app.services.proposal_jobs.generate_proposal", side_effect=RuntimeError("boom")):
        created = await create(client, auth_headers)
    with patch("app.services.proposal_jobs.generate_proposal", return_value=fake_result()):
        retry = await client.post(f"/api/v1/proposals/{created['id']}/run", headers=auth_headers)
    assert retry.status_code == 202
    body = (await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)).json()
    assert body["status"] == "completed"
    assert body["error_message"] is None


async def test_users_only_see_their_own_proposals(client, auth_headers) -> None:
    mine = await create(client, auth_headers, auto_run=False)
    other = await register(client, email="other@example.com")
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}

    assert (await client.get(f"/api/v1/proposals/{mine['id']}", headers=other_headers)).status_code == 404
    assert (await client.post(f"/api/v1/proposals/{mine['id']}/run", headers=other_headers)).status_code == 404
    assert (await client.get("/api/v1/proposals", headers=other_headers)).json() == []

    listed = (await client.get("/api/v1/proposals", headers=auth_headers)).json()
    assert [item["id"] for item in listed] == [mine["id"]]
    assert set(listed[0]) == {
        "id",
        "title",
        "client_name",
        "company_name",
        "status",
        "current_stage",
        "created_at",
        "updated_at",
    }


async def test_list_respects_limit_and_newest_first(client, auth_headers) -> None:
    for index in range(3):
        await create(client, auth_headers, title=f"Proposal số {index}", auto_run=False)
    listed = (await client.get("/api/v1/proposals?limit=2", headers=auth_headers)).json()
    assert [item["title"] for item in listed] == ["Proposal số 2", "Proposal số 1"]
    assert (await client.get("/api/v1/proposals?limit=0", headers=auth_headers)).status_code == 422


async def test_proposal_endpoints_require_login(client) -> None:
    assert (await client.get("/api/v1/proposals")).status_code == 401
    assert (await client.post("/api/v1/proposals", json=PAYLOAD)).status_code == 401
    assert (await client.get(f"/api/v1/proposals/{uuid4()}")).status_code == 401


async def test_unknown_proposal_is_404(client, auth_headers) -> None:
    assert (await client.get(f"/api/v1/proposals/{uuid4()}", headers=auth_headers)).status_code == 404
    assert (await client.get("/api/v1/proposals/not-a-uuid", headers=auth_headers)).status_code == 422


async def test_job_only_runs_queued_proposals(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    with patch("app.services.proposal_jobs.generate_proposal", return_value=fake_result()) as generate:
        await run_proposal_job(UUID(created["id"]))
    generate.assert_not_called()
    body = (await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)).json()
    assert body["status"] == "draft"


async def test_interrupted_jobs_are_marked_failed_on_startup(client, auth_headers) -> None:
    created = await create(client, auth_headers, auto_run=False)
    async with SessionFactory() as session:
        for status in ("queued", "running"):
            proposal = Proposal(user_id=None, status=status, **PAYLOAD)
            session.add(proposal)
        await session.commit()

    assert await fail_interrupted_jobs() == 2
    async with SessionFactory() as session:
        statuses = sorted((await session.scalars(select(Proposal.status))).all())
    assert statuses == ["draft", "failed", "failed"]
    body = (await client.get(f"/api/v1/proposals/{created['id']}", headers=auth_headers)).json()
    assert body["status"] == "draft"


async def test_health_reports_database(client) -> None:
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["database"] == "ok"


def test_public_error_message_keeps_safe_messages() -> None:
    assert public_error_message(ProposalGenerationError("Thiếu khóa")) == "Thiếu khóa"
    assert public_error_message(ValueError("")) == "Crew gặp lỗi (ValueError): không có mô tả"
    assert len(public_error_message(RuntimeError("x" * 5000))) == 1000
