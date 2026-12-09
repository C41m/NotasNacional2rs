"""conexao com o Google Drive

Revision ID: 014_create_drive_connections
Revises: 013_add_emissao_nfse
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa


revision = "014_create_drive_connections"
down_revision = "013_add_emissao_nfse"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "drive_connections",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "nome", sa.String(length=120), nullable=False, server_default="Google Drive"
        ),
        sa.Column(
            "auth_type",
            sa.String(length=30),
            nullable=False,
            server_default="service_account",
        ),
        sa.Column("root_folder_id", sa.String(length=200), nullable=False),
        sa.Column("root_folder_name", sa.String(length=255), nullable=True),
        sa.Column("credentials_encrypted", sa.Text(), nullable=False),
        sa.Column("account_email", sa.String(length=255), nullable=True),
        sa.Column("project_id", sa.String(length=255), nullable=True),
        sa.Column("ativo", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_test_ok", sa.Boolean(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_by",
            sa.Integer(),
            sa.ForeignKey("users.id"),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_table("drive_connections")
