"""identificador público (UUID) para solicitações

Revision ID: 012_add_ticket_public_id
Revises: 011_add_username
Create Date: 2026-11-30
"""
import uuid

from alembic import op
import sqlalchemy as sa

revision = "012_add_ticket_public_id"
down_revision = "011_add_username"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("solicitacoes", sa.Column("public_id", sa.String(length=36), nullable=True))

    conn = op.get_bind()
    for (ticket_id,) in conn.execute(sa.text("SELECT id FROM solicitacoes")).fetchall():
        conn.execute(
            sa.text("UPDATE solicitacoes SET public_id = :pid WHERE id = :id"),
            {"pid": str(uuid.uuid4()), "id": ticket_id},
        )

    op.alter_column("solicitacoes", "public_id", nullable=False)
    op.create_index(
        "ix_solicitacoes_public_id", "solicitacoes", ["public_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_solicitacoes_public_id", table_name="solicitacoes")
    op.drop_column("solicitacoes", "public_id")
