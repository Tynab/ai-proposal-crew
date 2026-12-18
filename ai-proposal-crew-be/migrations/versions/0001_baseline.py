"""Baseline: the schema of version 0.2.0.

Databases created before migrations existed (by `create_all`) already have some or all of
these tables, so every step checks first. Very old databases have no proposals.user_id.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())

    if "users" not in tables:
        op.create_table(
            "users",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("email", sa.String(320), nullable=False),
            sa.Column("full_name", sa.String(160), nullable=False),
            sa.Column("password_hash", sa.String(255), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    if "proposals" not in tables:
        op.create_table(
            "proposals",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("user_id", sa.Uuid(), nullable=True),
            sa.Column("title", sa.String(180), nullable=False),
            sa.Column("client_name", sa.String(160), nullable=False),
            sa.Column("company_name", sa.String(160), nullable=False),
            sa.Column("language", sa.String(30), nullable=False),
            sa.Column("client_brief", sa.Text(), nullable=False),
            sa.Column("service_description", sa.Text(), nullable=False),
            sa.Column("budget", sa.String(120), nullable=False),
            sa.Column("timeline", sa.String(120), nullable=False),
            sa.Column("constraints", sa.Text(), nullable=False),
            sa.Column("status", sa.String(30), nullable=False),
            sa.Column("current_stage", sa.String(120), nullable=False),
            sa.Column("requirements_analysis", sa.JSON(), nullable=True),
            sa.Column("solution_plan", sa.JSON(), nullable=True),
            sa.Column("risk_review", sa.JSON(), nullable=True),
            sa.Column("final_markdown", sa.Text(), nullable=True),
            sa.Column("error_message", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_proposals_status", "proposals", ["status"])
    elif "user_id" not in {column["name"] for column in inspector.get_columns("proposals")}:
        op.add_column("proposals", sa.Column("user_id", sa.Uuid(), nullable=True))

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes("proposals")}
    if "ix_proposals_user_id" not in indexes:
        op.create_index("ix_proposals_user_id", "proposals", ["user_id"])


def downgrade() -> None:
    op.drop_table("proposals")
    op.drop_table("users")
