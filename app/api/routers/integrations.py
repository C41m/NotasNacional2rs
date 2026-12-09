"""Configuracao da conexao com o Google Drive.

Somente admin. A chave da conta de servico entra criptografada, nunca e
devolvida e so e gravada depois que o teste de acesso passa.
"""
import json
import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import somente_admin, usuario_atual
from app.core.security import decrypt_bytes, encrypt_bytes
from app.models import DriveConnection, User
from app.schemas.drive import (
    DriveConnectionOut,
    DriveSaveRequest,
    DriveTestOut,
    DriveTestRequest,
)
from app.services.audit_service import registrar_acao
from app.services.drive_service import (
    DriveConfigError,
    parse_folder_id,
    testar_conexao,
    validar_credenciais,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/integrations", tags=["integracoes"])


def _conexao_ativa(db: Session) -> DriveConnection | None:
    return (
        db.query(DriveConnection)
        .filter(DriveConnection.ativo.is_(True))
        .order_by(DriveConnection.id.desc())
        .first()
    )


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _saida(conexao: DriveConnection | None) -> DriveConnectionOut:
    if not conexao:
        return DriveConnectionOut(conectado=False)
    return DriveConnectionOut(
        conectado=True,
        nome=conexao.nome,
        auth_type=conexao.auth_type,
        root_folder_id=conexao.root_folder_id,
        root_folder_name=conexao.root_folder_name,
        account_email=conexao.account_email,
        last_tested_at=conexao.last_tested_at,
        last_test_ok=conexao.last_test_ok,
        last_error=conexao.last_error,
    )


def _credenciais_salvas(conexao: DriveConnection) -> dict:
    try:
        return json.loads(decrypt_bytes(conexao.credentials_encrypted))
    except (ValueError, json.JSONDecodeError) as exc:
        logger.warning("Credencial do Drive ilegivel: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "A credencial salva nao pode ser lida. "
                "Reconecte o Google Drive com uma chave nova."
            ),
        ) from exc


@router.get("/drive", response_model=DriveConnectionOut)
def obter_conexao(
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    return _saida(_conexao_ativa(db))


@router.post("/drive/test", response_model=DriveTestOut)
def testar(
    payload: DriveTestRequest | None = None,
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    """Testa um rascunho (credenciais no corpo) ou a conexao ja salva."""
    if payload and (payload.credentials or payload.root_folder_id):
        if not payload.credentials or not payload.root_folder_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Envie o JSON da conta de servico e o link da pasta juntos.",
            )
        try:
            return testar_conexao(payload.credentials, payload.root_folder_id)
        except DriveConfigError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc

    conexao = _conexao_ativa(db)
    if not conexao:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Nenhuma conexao com o Google Drive configurada.",
        )

    credentials = _credenciais_salvas(conexao)
    try:
        resultado = testar_conexao(credentials, conexao.root_folder_id)
    except DriveConfigError as exc:
        conexao.last_tested_at = _agora()
        conexao.last_test_ok = False
        conexao.last_error = str(exc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    conexao.last_tested_at = _agora()
    conexao.last_test_ok = True
    conexao.last_error = None
    conexao.root_folder_name = resultado["pasta"]["nome"]
    db.commit()
    return resultado


@router.put("/drive", response_model=DriveConnectionOut)
def salvar_conexao(
    payload: DriveSaveRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(usuario_atual),
):
    # `somente_admin` nao e usado aqui porque precisamos do usuario para a
    # auditoria; a checagem de papel e explicita e acontece antes de qualquer
    # acesso ao Google.
    if admin.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a admin"
        )

    try:
        credentials = validar_credenciais(payload.credentials)
        folder_id = parse_folder_id(payload.root_folder_id)
        resultado = testar_conexao(credentials, folder_id)
    except DriveConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    conexao = _conexao_ativa(db)
    if conexao is None:
        conexao = DriveConnection(created_by=admin.id)
        db.add(conexao)

    conexao.nome = (payload.nome or "Google Drive").strip()[:120]
    conexao.auth_type = "service_account"
    conexao.root_folder_id = folder_id
    conexao.root_folder_name = resultado["pasta"]["nome"]
    conexao.credentials_encrypted = encrypt_bytes(json.dumps(credentials).encode())
    conexao.account_email = resultado["conta"]
    conexao.project_id = credentials.get("project_id")
    conexao.ativo = True
    conexao.last_tested_at = _agora()
    conexao.last_test_ok = True
    conexao.last_error = None
    db.flush()

    registrar_acao(
        db,
        "configurar",
        "drive",
        entidade_id=conexao.id,
        detalhes={
            "root_folder_id": folder_id,
            "root_folder_name": conexao.root_folder_name,
            "account_email": conexao.account_email,
        },
        usuario=admin,
        request=request,
        commit=False,
    )
    db.commit()
    db.refresh(conexao)
    return _saida(conexao)


@router.delete("/drive", status_code=status.HTTP_204_NO_CONTENT)
def desconectar(
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(usuario_atual),
):
    if admin.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a admin"
        )

    conexao = _conexao_ativa(db)
    if conexao:
        registrar_acao(
            db,
            "desconectar",
            "drive",
            entidade_id=conexao.id,
            detalhes={
                "root_folder_id": conexao.root_folder_id,
                "account_email": conexao.account_email,
            },
            usuario=admin,
            request=request,
            commit=False,
        )
        db.delete(conexao)
        db.commit()
