"""adiciona username para login interno (empresas continuam usando CNPJ)

Revision ID: 011_add_username
Revises: 010_create_auth_tickets_audit
Create Date: 2026-11-30
"""
import re

from alembic import op
import sqlalchemy as sa

revision = "011_add_username"
down_revision = "010_create_auth_tickets_audit"
branch_labels = None
depends_on = None


def _slug(texto: str) -> str:
    return re.sub(r"[^a-z0-9._-]", "", (texto or "").strip().lower())[:60]


def upgrade() -> None:
    op.add_column("users", sa.Column("username", sa.String(64), nullable=True))

    conn = op.get_bind()
    usuarios = conn.execute(
        sa.text("SELECT id, email, nome FROM users WHERE username IS NULL")
    ).fetchall()
    usados: set[str] = set()
    for uid, email, nome in usuarios:
        base = _slug((email or "").split("@")[0]) or _slug(nome) or f"usuario{uid}"
        candidato = base
        sufixo = 2
        while candidato in usados:
            candidato = f"{base}{sufixo}"
            sufixo += 1
        usados.add(candidato)
        conn.execute(
            sa.text("UPDATE users SET username = :username WHERE id = :id"),
            {"username": candidato, "id": uid},
        )

    op.create_index("ix_users_username", "users", ["username"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "username")
