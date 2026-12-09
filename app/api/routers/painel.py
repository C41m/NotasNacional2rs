"""Dados da empresa logada. O company_id vem sempre da sessão, nunca do cliente."""
from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.api.routers.nfse import (
    _apply_nota_filters,
    _notas_base_query,
    _nota_resumo_dict,
    notas_dashboard_series,
)
from app.core.database import get_db
from app.core.deps import usuario_atual
from app.models import User
from app.models.documento_fiscal import DocumentoFiscal, TipoDocumento
from app.models.nfse import Nfse
from app.schemas.common import PaginatedResponse
from app.schemas.documento_fiscal import DocumentoFiscalResumoOut
from app.schemas.nfse_detail import DashboardSerieItem, NotaResumoOut
from app.schemas.painel import PainelResumoOut
from app.services.danfse import gerar_danfse

router = APIRouter(prefix="/painel", tags=["painel"])


def _empresa_da_sessao(usuario: User) -> int:
    if usuario.role != "empresa" or usuario.company_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Acesso restrito a empresas"
        )
    return usuario.company_id


@router.get("/resumo", response_model=PainelResumoOut)
def painel_resumo(
    competencia_inicio: Optional[str] = Query(None),
    competencia_fim: Optional[str] = Query(None),
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    empresa_id = _empresa_da_sessao(usuario)
    query = _apply_nota_filters(
        select(
            func.count(Nfse.id).label("total_notas"),
            func.coalesce(func.sum(Nfse.valor_servico), 0).label("total_valor_servico"),
            func.coalesce(func.sum(Nfse.valor_iss), 0).label("total_iss"),
            func.coalesce(
                func.sum(case((func.lower(Nfse.role) == "prestado", 1), else_=0)), 0
            ).label("notas_prestadas"),
            func.coalesce(
                func.sum(case((func.lower(Nfse.role) == "tomado", 1), else_=0)), 0
            ).label("notas_tomadas"),
        )
        .join(DocumentoFiscal, Nfse.documento_fiscal_id == DocumentoFiscal.id)
        .where(
            DocumentoFiscal.tipo_documento == TipoDocumento.NFSE,
            DocumentoFiscal.ativo.is_(True),
        ),
        empresa_id=empresa_id,
        competencia_inicio=competencia_inicio,
        competencia_fim=competencia_fim,
    )
    row = db.execute(query).first()
    return PainelResumoOut(
        total_notas=row.total_notas or 0,
        total_valor_servico=float(row.total_valor_servico or 0),
        total_iss=float(row.total_iss or 0),
        notas_prestadas=int(row.notas_prestadas or 0),
        notas_tomadas=int(row.notas_tomadas or 0),
    )


@router.get("/series", response_model=List[DashboardSerieItem])
async def painel_series(
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    empresa_id = _empresa_da_sessao(usuario)
    return await notas_dashboard_series(
        empresa_id=empresa_id,
        competencia_inicio=None,
        competencia_fim=None,
        role=None,
        db=db,
        api_key="session",
    )


ORDENACAO_PAINEL = {
    "competencia": Nfse.competencia,
    "numero": Nfse.numero_nfse,
    "contraparte": func.coalesce(Nfse.razao_social_tomador, Nfse.razao_social_prestador),
    "servico": Nfse.descricao_servico,
    "situacao": DocumentoFiscal.situacao,
    "valor": Nfse.valor_servico,
}


@router.get("/notas", response_model=PaginatedResponse[NotaResumoOut])
def painel_notas(
    competencia_inicio: Optional[str] = Query(None),
    competencia_fim: Optional[str] = Query(None),
    role: Optional[str] = Query(None),
    situacao: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    ordenar_por: str = Query("competencia"),
    direcao: str = Query("desc"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    empresa_id = _empresa_da_sessao(usuario)
    base = _apply_nota_filters(
        _notas_base_query(),
        empresa_id=empresa_id,
        competencia_inicio=competencia_inicio,
        competencia_fim=competencia_fim,
        role=role,
        situacao=situacao,
        search=search,
    )
    coluna = ORDENACAO_PAINEL.get(ordenar_por, Nfse.competencia)
    ordem = coluna.asc().nullslast() if direcao == "asc" else coluna.desc().nullslast()
    total = db.execute(select(func.count()).select_from(base.subquery())).scalar() or 0
    offset = (page - 1) * page_size
    rows = db.execute(
        base.order_by(ordem, Nfse.id.desc()).offset(offset).limit(page_size)
    ).all()
    return PaginatedResponse[NotaResumoOut](
        items=[_nota_resumo_dict(n, doc, emp) for n, doc, emp in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total else 0,
    )


@router.get("/documentos", response_model=PaginatedResponse[DocumentoFiscalResumoOut])
def painel_documentos(
    competencia_inicio: Optional[str] = Query(None),
    competencia_fim: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    empresa_id = _empresa_da_sessao(usuario)
    query = select(DocumentoFiscal).where(
        DocumentoFiscal.empresa_id == empresa_id, DocumentoFiscal.ativo.is_(True)
    )
    if competencia_inicio:
        query = query.where(DocumentoFiscal.periodo >= competencia_inicio)
    if competencia_fim:
        query = query.where(DocumentoFiscal.periodo <= competencia_fim)

    total = db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0
    rows = db.execute(
        query.order_by(DocumentoFiscal.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return PaginatedResponse[DocumentoFiscalResumoOut](
        items=[DocumentoFiscalResumoOut.model_validate(doc) for doc in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total else 0,
    )


@router.get("/notas/{nota_id}/danfse")
async def painel_nota_danfse(
    nota_id: int,
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    """DANFSe da nota da empresa da sessão — nunca de outra empresa."""
    empresa_id = _empresa_da_sessao(usuario)
    nota = db.execute(
        select(Nfse)
        .join(DocumentoFiscal, Nfse.documento_fiscal_id == DocumentoFiscal.id)
        .where(
            Nfse.id == nota_id,
            DocumentoFiscal.empresa_id == empresa_id,
            DocumentoFiscal.ativo.is_(True),
        )
    ).scalar_one_or_none()
    if not nota or not nota.xml_original:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Nota não encontrada")

    doc = db.execute(
        select(DocumentoFiscal).where(DocumentoFiscal.id == nota.documento_fiscal_id)
    ).scalar_one_or_none()
    situacao = (doc.situacao if doc else "normal") or "normal"
    stc = 2 if situacao == "cancelada" else (1 if situacao == "substituida" else 0)
    try:
        pdf = await gerar_danfse(nota.xml_original, stc=stc)
    except (RuntimeError, httpx.HTTPError):
        # Não expõe a URL/configuração do serviço externo ao cliente.
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY,
            "O serviço de geração do PDF está temporariamente indisponível.",
        )

    nome = f"DANFSe_{nota.chave_acesso or nota.numero_nfse or nota_id}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
