"""auth, sessoes, solicitacoes e auditoria de acessos

Revision ID: 010_create_auth_tickets_audit
Revises: 009_add_xml_hash_nfse, b0883227e91d
Create Date: 2026-11-26

 Tambem funde os dois heads existentes (branch nfse e branch folha).
"""
from alembic import op
import sqlalchemy as sa

revision = "010_create_auth_tickets_audit"
down_revision = ("009_add_xml_hash_nfse", "b0883227e91d")
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("nome", sa.String(255), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("cnpj", sa.String(14), nullable=True),
        sa.Column("company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column(
            "must_change_password", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("cnpj", name="uq_users_cnpj"),
        sa.UniqueConstraint("company_id", name="uq_users_company_id"),
    )
    op.create_index("ix_users_role", "users", ["role"])

    op.create_table(
        "sessoes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("token", name="uq_sessoes_token"),
    )
    op.create_index("ix_sessoes_user_id", "sessoes", ["user_id"])

    op.create_table(
        "solicitacoes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "company_id", sa.Integer(), sa.ForeignKey("companies.id"), nullable=False
        ),
        sa.Column("assunto", sa.String(255), nullable=False),
        sa.Column(
            "status", sa.String(20), nullable=False, server_default="aberta"
        ),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("viewed_at_internal", sa.DateTime(timezone=True), nullable=True),
        sa.Column("viewed_at_company", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_solicitacoes_company_id", "solicitacoes", ["company_id"])
    op.create_index("ix_solicitacoes_created_by_id", "solicitacoes", ["created_by_id"])
    op.create_index("ix_solicitacoes_status", "solicitacoes", ["status"])

    op.create_table(
        "mensagens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "ticket_id",
            sa.Integer(),
            sa.ForeignKey("solicitacoes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("corpo", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_mensagens_ticket_id", "mensagens", ["ticket_id"])
    op.create_index("ix_mensagens_author_id", "mensagens", ["author_id"])

    op.create_table(
        "anexos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey("mensagens.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("nome_original", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("tamanho", sa.Integer(), nullable=False),
        sa.Column("conteudo", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_anexos_message_id", "anexos", ["message_id"])

    op.create_table(
        "auditoria_acessos",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("acao", sa.String(50), nullable=False),
        sa.Column("entidade", sa.String(50), nullable=False),
        sa.Column("entidade_id", sa.Integer(), nullable=True),
        sa.Column("detalhes", sa.JSON(), nullable=True),
        sa.Column("ip", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(255), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
    )
    op.create_index("ix_auditoria_acessos_user_id", "auditoria_acessos", ["user_id"])
    op.create_index("ix_auditoria_acessos_acao", "auditoria_acessos", ["acao"])
    op.create_index("ix_auditoria_acessos_created_at", "auditoria_acessos", ["created_at"])


def downgrade() -> None:
    op.drop_table("auditoria_acessos")
    op.drop_table("anexos")
    op.drop_table("mensagens")
    op.drop_table("solicitacoes")
    op.drop_table("sessoes")
    op.drop_table("users")
