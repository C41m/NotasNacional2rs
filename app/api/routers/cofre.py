"""Cofre de documentos: sincronizacao com o Drive e consulta do indice.

Somente admin. A leitura do PDF vem do Postgres (copia do cofre), nunca de um
link do Drive.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import somente_admin, usuario_atual
from app.models import (
    Company,
    CofreArquivo,
    CofreJob,
    DriveConnection,
    User,
)
from app.schemas.cofre import (
    CofreArquivoOut,
    CofreArquivosOut,
    CofreJobOut,
    CofreStatusOut,
)
from app.services.audit_service import registrar_acao
from app.services.cofre_service import sincronizar

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cofre", tags=["cofre"])

STATUS_VALIDOS = {
    "pendente",
    "classificado",
    "sem_texto",
    "protegido",
    "layout_desconhecido",
    "empresa_nao_cadastrada",
    "ignorado",
    "erro",
}


def _job_atual(db: Session) -> CofreJob | None:
    return db.query(CofreJob).order_by(CofreJob.created_at.desc()).first()


def _job_em_andamento(db: Session) -> CofreJob | None:
    return (
        db.query(CofreJob)
        .filter(CofreJob.status.in_(("queued", "running")))
        .order_by(CofreJob.created_at.desc())
        .first()
    )


@router.get("/status", response_model=CofreStatusOut)
def status_cofre(
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    conexao = (
        db.query(DriveConnection)
        .filter(DriveConnection.ativo.is_(True))
        .order_by(DriveConnection.id.desc())
        .first()
    )

    contagens = dict(
        db.query(CofreArquivo.status, func.count(CofreArquivo.id))
        .group_by(CofreArquivo.status)
        .all()
    )
    total = sum(contagens.values())

    job = _job_atual(db)
    return CofreStatusOut(
        conectado=conexao is not None,
        pasta_raiz=conexao.root_folder_name if conexao else None,
        job=CofreJobOut.model_validate(job) if job else None,
        resumo=contagens,
        total=total,
    )


@router.post("/sincronizar", response_model=CofreJobOut, status_code=status.HTTP_202_ACCEPTED)
def iniciar_sincronizacao(
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(usuario_atual),
):
    if admin.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a admin"
        )

    conexao = (
        db.query(DriveConnection)
        .filter(DriveConnection.ativo.is_(True))
        .order_by(DriveConnection.id.desc())
        .first()
    )
    if not conexao:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conecte o Google Drive antes de sincronizar.",
        )

    if _job_em_andamento(db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ja existe uma sincronizacao em andamento.",
        )

    job = CofreJob(status="queued", created_by=admin.id)
    db.add(job)
    db.flush()

    registrar_acao(
        db,
        "sincronizar",
        "cofre",
        entidade_id=None,
        detalhes={"job_id": job.id, "pasta": conexao.root_folder_name},
        usuario=admin,
        request=request,
        commit=False,
    )
    db.commit()
    db.refresh(job)

    background_tasks.add_task(sincronizar, job.id)
    return CofreJobOut.model_validate(job)


@router.get("/arquivos", response_model=CofreArquivosOut)
def listar_arquivos(
    status_filtro: Optional[str] = Query(None, alias="status"),
    tipo: Optional[str] = Query(None),
    empresa_id: Optional[int] = Query(None),
    periodo: Optional[str] = Query(None),
    busca: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    consulta = db.query(CofreArquivo)

    if status_filtro:
        if status_filtro not in STATUS_VALIDOS:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Status invalido: {status_filtro}",
            )
        consulta = consulta.filter(CofreArquivo.status == status_filtro)
    if tipo:
        consulta = consulta.filter(CofreArquivo.tipo_documento == tipo)
    if empresa_id:
        consulta = consulta.filter(CofreArquivo.empresa_id == empresa_id)
    if periodo:
        consulta = consulta.filter(CofreArquivo.periodo == periodo)
    if busca:
        termo = f"%{busca.strip()}%"
        consulta = consulta.filter(
            CofreArquivo.nome.ilike(termo) | CofreArquivo.pasta_caminho.ilike(termo)
        )

    total = consulta.count()
    linhas = (
        consulta.order_by(CofreArquivo.pasta_caminho, CofreArquivo.nome)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    empresas = {
        empresa.id: empresa.nome
        for empresa in db.query(Company)
        .filter(Company.id.in_({linha.empresa_id for linha in linhas if linha.empresa_id}))
        .all()
    }

    itens = []
    for linha in linhas:
        pendencias: list[str] = []
        extraido: dict = {}
        if linha.pendencias:
            try:
                pendencias = json.loads(linha.pendencias)
            except json.JSONDecodeError:
                pendencias = []
        if linha.extraido:
            try:
                extraido = json.loads(linha.extraido)
            except json.JSONDecodeError:
                extraido = {}

        itens.append(
            CofreArquivoOut(
                id=linha.id,
                nome=linha.nome,
                pasta_caminho=linha.pasta_caminho,
                status=linha.status,
                tipo_documento=linha.tipo_documento,
                cnpj=linha.cnpj,
                razao_social=extraido.get("razao_social"),
                empresa_id=linha.empresa_id,
                empresa_nome=empresas.get(linha.empresa_id),
                periodo=linha.periodo,
                tamanho=linha.tamanho,
                texto_chars=linha.texto_chars,
                documento_fiscal_id=linha.documento_fiscal_id,
                pendencias=pendencias,
                erro=linha.erro,
                modified_time=linha.modified_time,
            )
        )

    return CofreArquivosOut(items=itens, total=total, page=page, page_size=page_size)


@router.get("/arquivos/{arquivo_id}/pdf")
def baixar_pdf(
    arquivo_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    arquivo = db.get(CofreArquivo, arquivo_id)
    if not arquivo or not arquivo.conteudo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Arquivo nao encontrado no cofre.",
        )

    nome = re.sub(r"[^A-Za-z0-9._-]", "_", arquivo.nome or f"documento-{arquivo.id}.pdf")
    if not nome.lower().endswith(".pdf"):
        nome += ".pdf"

    return Response(
        content=arquivo.conteudo.conteudo,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{nome}"'},
    )


@router.post("/reprocessar/{arquivo_id}", response_model=CofreArquivoOut)
def reprocessar(
    arquivo_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(somente_admin),
):
    """Reabre um arquivo para a proxima sincronizacao reler o PDF."""
    arquivo = db.get(CofreArquivo, arquivo_id)
    if not arquivo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Arquivo nao encontrado."
        )

    arquivo.status = "pendente"
    arquivo.erro = None
    db.commit()
    return CofreArquivoOut(
        id=arquivo.id,
        nome=arquivo.nome,
        pasta_caminho=arquivo.pasta_caminho,
        status=arquivo.status,
        tipo_documento=arquivo.tipo_documento,
        cnpj=arquivo.cnpj,
        empresa_id=arquivo.empresa_id,
        periodo=arquivo.periodo,
        tamanho=arquivo.tamanho,
        texto_chars=arquivo.texto_chars,
        documento_fiscal_id=arquivo.documento_fiscal_id,
        erro=arquivo.erro,
        modified_time=arquivo.modified_time,
    )
