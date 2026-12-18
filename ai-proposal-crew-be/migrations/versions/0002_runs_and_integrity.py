"""Run tracking, token revocation and referential integrity.

- users.token_version: bumped on logout to revoke issued tokens.
- proposals.current_step: how many agents have finished in the current run.
- proposals.user_id now references users.id (orphaned ids are cleared first).
- Index (user_id, created_at) for the per-user proposal list.
- proposal_runs: one row per queued run, for the per-user daily limit.

Revision ID: 0002_runs_and_integrity
Revises: 0001_baseline
Create Date: 2026-12-19
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_runs_and_integrity"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))

    op.execute(
        "UPDATE proposals SET user_id = NULL WHERE user_id IS NOT NULL AND user_id NOT IN (SELECT id FROM users)"
    )
    with op.batch_alter_table("proposals") as batch:
        batch.add_column(sa.Column("current_step", sa.Integer(), nullable=False, server_default="0"))
        batch.create_foreign_key("fk_proposals_user_id_users", "users", ["user_id"], ["id"], ondelete="CASCADE")
        batch.create_index("ix_proposals_user_created", ["user_id", "created_at"])

    op.create_table(
        "proposal_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("proposal_id", sa.Uuid(), sa.ForeignKey("proposals.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_proposal_runs_user_created", "proposal_runs", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_table("proposal_runs")
    with op.batch_alter_table("proposals") as batch:
        batch.drop_index("ix_proposals_user_created")
        batch.drop_constraint("fk_proposals_user_id_users", type_="foreignkey")
        batch.drop_column("current_step")
    with op.batch_alter_table("users") as batch:
        batch.drop_column("token_version")
