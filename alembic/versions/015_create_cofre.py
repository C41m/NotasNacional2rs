"""indice e conteudo do cofre de documentos

Revision ID: 015_create_cofre
Revises: 014_create_drive_connections
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision = "015_create_cofre"
down_revision = "014_create_drive_connections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cofre_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True, nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("total_pastas", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_arquivos", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_pdfs", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("processados", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("classificados", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("ignorados", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("erros", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("mensagem", sa.Text(), nullable=True),
        sa.Column("iniciado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finalizado_em", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )

    op.create_table(
        "cofre_arquivos",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("drive_file_id", sa.String(length=200), nullable=False),
        sa.Column(
            "drive_connection_id",
            sa.Integer(),
            sa.ForeignKey("drive_connections.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("pasta_id", sa.String(length=200), nullable=True),
        sa.Column("pasta_caminho", sa.String(length=1000), nullable=True),
        sa.Column("nome", sa.String(length=500), nullable=False),
        sa.Column("mime", sa.String(length=120), nullable=True),
        sa.Column("tamanho", sa.BigInteger(), nullable=True),
        sa.Column("md5", sa.String(length=64), nullable=True),
        sa.Column("modified_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pendente"),
        sa.Column("tipo_documento", sa.String(length=20), nullable=True),
        sa.Column("cnpj", sa.String(length=14), nullable=True),
        sa.Column("empresa_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=True),
        sa.Column("periodo", sa.String(length=7), nullable=True),
        sa.Column(
            "documento_fiscal_id",
            sa.Integer(),
            sa.ForeignKey("documentos_fiscais.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("texto", sa.Text(), nullable=True),
        sa.Column("texto_chars", sa.Integer(), nullable=True),
        sa.Column("conteudo_hash", sa.String(length=64), nullable=True),
        sa.Column("conteudo_bytes", sa.BigInteger(), nullable=True),
        sa.Column("extraido", sa.Text(), nullable=True),
        sa.Column("pendencias", sa.Text(), nullable=True),
        sa.Column("erro", sa.Text(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_cofre_arquivos_drive_file_id", "cofre_arquivos", ["drive_file_id"], unique=True)
    op.create_index("ix_cofre_arquivos_pasta_id", "cofre_arquivos", ["pasta_id"])
    op.create_index("ix_cofre_arquivos_status", "cofre_arquivos", ["status"])
    op.create_index("ix_cofre_arquivos_cnpj", "cofre_arquivos", ["cnpj"])
    op.create_index("ix_cofre_arquivos_empresa_id", "cofre_arquivos", ["empresa_id"])
    op.create_index("ix_cofre_arquivos_periodo", "cofre_arquivos", ["periodo"])

    op.create_table(
        "cofre_arquivo_conteudo",
        sa.Column(
            "arquivo_id",
            sa.Integer(),
            sa.ForeignKey("cofre_arquivos.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("conteudo", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("cofre_arquivo_conteudo")
    op.drop_index("ix_cofre_arquivos_periodo", table_name="cofre_arquivos")
    op.drop_index("ix_cofre_arquivos_empresa_id", table_name="cofre_arquivos")
    op.drop_index("ix_cofre_arquivos_cnpj", table_name="cofre_arquivos")
    op.drop_index("ix_cofre_arquivos_status", table_name="cofre_arquivos")
    op.drop_index("ix_cofre_arquivos_pasta_id", table_name="cofre_arquivos")
    op.drop_index("ix_cofre_arquivos_drive_file_id", table_name="cofre_arquivos")
    op.drop_table("cofre_arquivos")
    op.drop_table("cofre_jobs")
