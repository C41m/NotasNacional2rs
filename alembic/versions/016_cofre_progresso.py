"""progresso da sincronizacao do cofre

Revision ID: 016_cofre_progresso
Revises: 015_create_cofre
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa


revision = "016_cofre_progresso"
down_revision = "015_create_cofre"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("cofre_jobs", sa.Column("fase", sa.String(length=20), nullable=True))
    op.add_column(
        "cofre_jobs",
        sa.Column("avaliados", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("cofre_jobs", "avaliados")
    op.drop_column("cofre_jobs", "fase")
