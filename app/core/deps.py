"""Dependencias de autenticacao e autorizacao compartilhadas pelos routers."""
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import User, UserSession

SESSION_COOKIE = "2rs_session"
ROTAS_LIBERADAS_SEM_TROCA = (
    "/auth/me",
    "/auth/change-password",
    "/auth/logout",
)


def _nao_autorizado(detail: str = "Sessao invalida ou expirada") -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise _nao_autorizado("Login necessario")

    sessao = db.query(UserSession).filter(UserSession.token == token).first()
    if not sessao:
        raise _nao_autorizado()

    expira_em = sessao.expires_at
    if expira_em.tzinfo is None:
        expira_em = expira_em.replace(tzinfo=timezone.utc)
    if expira_em < datetime.now(timezone.utc):
        raise _nao_autorizado()

    usuario = (
        db.query(User)
        .filter(User.id == sessao.user_id, User.is_active.is_(True))
        .first()
    )
    if not usuario:
        raise _nao_autorizado()

    if (
        usuario.must_change_password
        and request.url.path not in ROTAS_LIBERADAS_SEM_TROCA
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Troca de senha obrigatoria no primeiro acesso",
        )
    return usuario


def somente_interno(usuario: User = Depends(usuario_atual)) -> User:
    if usuario.role not in ("admin", "funcionario"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a 2RS")
    return usuario


def somente_admin(usuario: User = Depends(usuario_atual)) -> User:
    if usuario.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a admin")
    return usuario


def somente_empresa(usuario: User = Depends(usuario_atual)) -> User:
    if usuario.role != "empresa":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito a empresas",
        )
    return usuario
