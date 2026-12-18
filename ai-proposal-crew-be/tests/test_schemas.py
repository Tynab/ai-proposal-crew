import pytest
from pydantic import ValidationError

from app.schemas import ProposalCreate, ProposalSummary, UserLogin, UserRegister


def valid_payload() -> dict:
    return {
        "title": "CRM Transformation Proposal",
        "client_name": "Acme Retail",
        "company_name": "Nova Consulting",
        "client_brief": "Acme needs a unified CRM implementation for sales and support teams across three regions.",
        "service_description": (
            "We provide discovery, solution design, implementation, migration, training, and support."
        ),
    }


def test_proposal_create_normalizes_required_text() -> None:
    payload = valid_payload()
    payload["title"] = "  CRM Transformation Proposal  "
    assert ProposalCreate(**payload).title == "CRM Transformation Proposal"


def test_proposal_create_strips_optional_text() -> None:
    payload = valid_payload() | {"budget": "  500 triệu  ", "constraints": "\n  On-premise only \n"}
    proposal = ProposalCreate(**payload)
    assert proposal.budget == "500 triệu"
    assert proposal.constraints == "On-premise only"


def test_proposal_create_rejects_short_brief() -> None:
    payload = valid_payload()
    payload["client_brief"] = "Too short"
    with pytest.raises(ValidationError):
        ProposalCreate(**payload)


@pytest.mark.parametrize("field", ["title", "client_name", "company_name"])
def test_proposal_create_rejects_whitespace_only_text(field: str) -> None:
    payload = valid_payload()
    payload[field] = "          "
    with pytest.raises(ValidationError):
        ProposalCreate(**payload)


def test_proposal_create_rejects_unknown_language() -> None:
    with pytest.raises(ValidationError):
        ProposalCreate(**valid_payload(), language="Français")


def test_register_normalizes_email_and_name() -> None:
    user = UserRegister(
        full_name="  Nguyễn Minh Anh  ",
        email="  MINH.ANH@EXAMPLE.COM  ",
        password="a-secure-password",
    )
    assert user.full_name == "Nguyễn Minh Anh"
    assert user.email == "minh.anh@example.com"


def test_register_keeps_password_as_typed() -> None:
    user = UserRegister(full_name="An", email="an@example.com", password="  spaced pass  ")
    assert user.password == "  spaced pass  "


@pytest.mark.parametrize("email", ["not-an-email", "a@", "@example.com", "a b@example.com"])
def test_register_rejects_invalid_email(email: str) -> None:
    with pytest.raises(ValidationError):
        UserRegister(full_name="An", email=email, password="a-secure-password")


def test_register_rejects_password_over_72_bytes() -> None:
    with pytest.raises(ValidationError):
        UserRegister(full_name="An", email="an@example.com", password="ệ" * 30)


def test_register_rejects_blank_name() -> None:
    with pytest.raises(ValidationError):
        UserRegister(full_name="    ", email="an@example.com", password="a-secure-password")


def test_login_normalizes_email() -> None:
    assert UserLogin(email=" AN@Example.com ", password="x").email == "an@example.com"


def test_summary_accepts_draft_status() -> None:
    from datetime import datetime, timezone
    from uuid import uuid4

    now = datetime.now(timezone.utc)
    summary = ProposalSummary(
        id=uuid4(),
        title="T",
        client_name="C",
        company_name="Co",
        status="draft",
        current_stage="Chưa chạy Crew",
        created_at=now,
        updated_at=now,
    )
    assert summary.status == "draft"
