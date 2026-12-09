import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.auth import hash_senha, nova_sessao, validar_forca_senha, verificar_senha
from app.core.config import settings
from app.core.database import get_db
from app.core.deps import SESSION_COOKIE, usuario_atual
from app.models import User, UserSession
from app.schemas.auth import ChangePasswordRequest, LoginRequest, UserOut
from app.services.audit_service import registrar_acao

router = APIRouter(prefix="/auth", tags=["auth"])

# ponytail: janela deslizante em memória, reinicia a cada deploy;
# trocar por Redis se precisar de limite entre réplicas.
_TENTATIVAS: dict[str, list[float]] = defaultdict(list)
_LIMITE = 10
_JANELA_SEGUNDOS = 60


def _verificar_limite(request: Request) -> None:
    # Atrás de proxy reverso (Vercel), X-Forwarded-For identifica o cliente real.
    encaminhado = ""
    if request.headers.get("x-forwarded-proto"):
        encaminhado = request.headers.get("x-forwarded-for", "")
    ip = encaminhado.split(",")[0].strip() if encaminhado else (
        request.client.host if request.client else "desconhecido"
    )
    agora = time.monotonic()
    janela = [t for t in _TENTATIVAS[ip] if agora - t <= _JANELA_SEGUNDOS]
    if len(janela) >= _LIMITE:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas tentativas. Tente novamente em instantes.",
        )
    janela.append(agora)
    _TENTATIVAS[ip] = janela


def _secure_cookie(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto") == "https"
    )


@router.post("/login", response_model=UserOut)
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    _verificar_limite(request)
    identificador = body.identifier.strip()

    # E-mail não é credencial de acesso: internos usam usuário, empresas usam CNPJ.
    if "@" in identificador:
        identificador = ""

    digitos = re.sub(r"[^0-9]", "", identificador)
    if len(digitos) == 14:
        identificador = digitos
    elif identificador:
        identificador = identificador.lower()

    usuario = (
        db.query(User)
        .filter(or_(User.cnpj == identificador, User.username == identificador))
        .first()
    )
    if (
        not usuario
        or not usuario.is_active
        or not verificar_senha(body.password, usuario.password_hash)
    ):
        registrar_acao(
            db,
            "login_falha",
            "usuario",
            detalhes={"identifier": body.identifier[:255]},
            request=request,
        )
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Credenciais inválidas")

    token = nova_sessao()
    db.add(
        UserSession(
            token=token,
            user_id=usuario.id,
            expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.SESSION_HOURS),
        )
    )
    registrar_acao(
        db, "login_sucesso", "usuario", usuario=usuario, request=request, commit=False
    )
    db.commit()

    seguro = _secure_cookie(request)
    response.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        secure=seguro,
        samesite="none" if seguro else "lax",
        max_age=settings.SESSION_HOURS * 3600,
        path="/",
    )
    return UserOut.model_validate(usuario)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        sessao = db.query(UserSession).filter(UserSession.token == token).first()
        usuario = db.query(User).filter(User.id == sessao.user_id).first() if sessao else None
        if sessao:
            db.delete(sessao)
        registrar_acao(db, "logout", "usuario", usuario=usuario, request=request, commit=False)
        db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me", response_model=UserOut)
def me(usuario: User = Depends(usuario_atual)):
    return UserOut.model_validate(usuario)


@router.post("/change-password", response_model=UserOut)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    if not verificar_senha(body.current_password, usuario.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Senha atual incorreta")
    validar_forca_senha(body.new_password, usuario.username or usuario.cnpj or "")

    usuario.password_hash = hash_senha(body.new_password)
    usuario.must_change_password = False
    registrar_acao(
        db,
        "troca_senha",
        "usuario",
        entidade_id=usuario.id,
        usuario=usuario,
        request=request,
        commit=False,
    )
    db.commit()
    db.refresh(usuario)
    return UserOut.model_validate(usuario)
