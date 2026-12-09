from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.auth import hash_senha, nova_sessao, validar_forca_senha
from app.core.database import get_db
from app.core.deps import somente_admin, somente_interno
from app.models import User, UserSession
from app.schemas.auth import FuncionarioCreate, TemporaryPasswordOut, UserOut, UserUpdate
from app.services.audit_service import registrar_acao

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/", response_model=List[UserOut])
def listar_usuarios_internos(
    search: str = "",
    usuario: User = Depends(somente_interno),
    db: Session = Depends(get_db),
):
    """Lista apenas usuários internos (admin/funcionario); contas de empresa
    continuam gerenciadas pelo cadastro de Empresas."""
    query = db.query(User).filter(User.role.in_(["admin", "funcionario"]))
    termo = search.strip()
    if termo:
        query = query.filter(
            or_(User.nome.ilike(f"%{termo}%"), User.username.ilike(f"%{termo}%"))
        )
    return query.order_by(User.nome, User.id).all()


@router.post("/", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def criar_funcionario(
    body: FuncionarioCreate,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    validar_forca_senha(body.password, body.username)
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status.HTTP_409_CONFLICT, "Usuário já cadastrado")

    usuario = User(
        role="funcionario",
        nome=body.nome,
        username=body.username,
        password_hash=hash_senha(body.password),
        must_change_password=False,
        is_active=True,
    )
    db.add(usuario)
    registrar_acao(
        db,
        "usuario_criado",
        "usuario",
        detalhes={"username": body.username, "role": "funcionario"},
        usuario=admin,
        request=request,
        commit=False,
    )
    db.commit()
    db.refresh(usuario)
    return UserOut.model_validate(usuario)


@router.patch("/{user_id}", response_model=UserOut)
def atualizar_usuario(
    user_id: int,
    body: UserUpdate,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    alvo = db.query(User).filter(User.id == user_id).first()
    if not alvo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    if alvo.role not in ("admin", "funcionario"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Esta rota gerencia apenas usuários internos",
        )

    dados = body.model_dump(exclude_unset=True)
    alterados: list[str] = []

    username = dados.get("username")
    if username is not None and username != alvo.username:
        if alvo.id == admin.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Não é possível alterar o próprio usuário de acesso",
            )
        if db.query(User).filter(
            User.username == username, User.id != alvo.id
        ).first():
            raise HTTPException(status.HTTP_409_CONFLICT, "Usuário já cadastrado")
        alvo.username = username
        # A credencial mudou: encerra sessões antigas do alvo.
        db.query(UserSession).filter(UserSession.user_id == alvo.id).delete()
        alterados.append("username")

    nome = dados.get("nome")
    if nome is not None and nome.strip() and nome.strip() != alvo.nome:
        alvo.nome = nome.strip()
        alterados.append("nome")

    ativo = dados.get("is_active")
    if ativo is not None and ativo != alvo.is_active:
        if not ativo:
            if alvo.id == admin.id:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "Não é possível desativar a própria conta",
                )
            if alvo.role == "admin":
                admins_ativos = db.query(User).filter(
                    User.role == "admin", User.is_active.is_(True)
                ).count()
                if admins_ativos <= 1:
                    raise HTTPException(
                        status.HTTP_422_UNPROCESSABLE_ENTITY,
                        "Não é possível desativar o último administrador",
                    )
            db.query(UserSession).filter(UserSession.user_id == alvo.id).delete()
        alvo.is_active = ativo
        alterados.append("is_active")

    if alterados:
        registrar_acao(
            db,
            "usuario_atualizado",
            "usuario",
            entidade_id=alvo.id,
            detalhes={"campos": alterados},
            usuario=admin,
            request=request,
            commit=False,
        )

    db.commit()
    db.refresh(alvo)
    return UserOut.model_validate(alvo)


@router.post("/{user_id}/reset-password", response_model=TemporaryPasswordOut)
def gerar_senha_provisoria(
    user_id: int,
    request: Request,
    admin: User = Depends(somente_admin),
    db: Session = Depends(get_db),
):
    alvo = db.query(User).filter(User.id == user_id).first()
    if not alvo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Usuário não encontrado")
    if alvo.role == "admin":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Não é possível redefinir a senha de um administrador por esta rota",
        )

    temporaria = nova_sessao()[:16]
    alvo.password_hash = hash_senha(temporaria)
    alvo.must_change_password = True
    db.query(UserSession).filter(UserSession.user_id == alvo.id).delete()

    registrar_acao(
        db,
        "senha_provisoria_gerada",
        "usuario",
        entidade_id=alvo.id,
        usuario=admin,
        request=request,
        commit=False,
    )
    db.commit()
    return TemporaryPasswordOut(temporary_password=temporaria)
