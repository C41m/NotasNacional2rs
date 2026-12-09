"""tipo da solicitação e dados estruturados de emissão de NFS-e

Revision ID: 013_add_emissao_nfse
Revises: 012_add_ticket_public_id
Create Date: 2026-12-03
"""
from alembic import op
import sqlalchemy as sa


revision = "013_add_emissao_nfse"
down_revision = "012_add_ticket_public_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "solicitacoes",
        sa.Column(
            "tipo", sa.String(length=20), nullable=False, server_default="duvida"
        ),
    )

    op.create_table(
        "solicitacao_emissao",
        sa.Column(
            "ticket_id",
            sa.Integer(),
            sa.ForeignKey("solicitacoes.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("tomador_tipo", sa.String(length=2), nullable=False),
        sa.Column("tomador_documento", sa.String(length=14), nullable=False),
        sa.Column("tomador_nome", sa.String(length=255), nullable=False),
        sa.Column("tomador_im", sa.String(length=20), nullable=True),
        sa.Column("tomador_email", sa.String(length=255), nullable=True),
        sa.Column("tomador_telefone", sa.String(length=20), nullable=True),
        sa.Column("cep", sa.String(length=8), nullable=False),
        sa.Column("logradouro", sa.String(length=255), nullable=False),
        sa.Column("numero", sa.String(length=20), nullable=False),
        sa.Column("complemento", sa.String(length=120), nullable=True),
        sa.Column("bairro", sa.String(length=120), nullable=False),
        sa.Column("municipio", sa.String(length=150), nullable=False),
        sa.Column("uf", sa.String(length=2), nullable=False),
        sa.Column("descricao_servico", sa.Text(), nullable=False),
        sa.Column("valor_servico", sa.Numeric(15, 2), nullable=False),
        sa.Column("competencia", sa.String(length=7), nullable=False),
        sa.Column("municipio_prestacao", sa.String(length=150), nullable=True),
        sa.Column("uf_prestacao", sa.String(length=2), nullable=True),
        sa.Column("iss_retido", sa.Boolean(), nullable=True),
        sa.Column("observacoes", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("solicitacao_emissao")
    op.drop_column("solicitacoes", "tipo")
