"""Registro unico de eventos de auditoria de acesso."""
from fastapi import Request
from sqlalchemy.orm import Session

from app.models import AuditLog, User


def registrar_acao(
    db: Session,
    acao: str,
    entidade: str,
    *,
    entidade_id: int | None = None,
    detalhes: dict | None = None,
    usuario: User | None = None,
    request: Request | None = None,
    commit: bool = True,
) -> AuditLog:
    log = AuditLog(
        user_id=usuario.id if usuario else None,
        acao=acao,
        entidade=entidade,
        entidade_id=entidade_id,
        detalhes=detalhes,
        ip=request.client.host if request and request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:255] if request else None,
    )
    db.add(log)
    if commit:
        db.commit()
    return log
