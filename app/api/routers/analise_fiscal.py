"""Analise cruzada entre o PGDAS-D (cofre) e as NFS-e emitidas.

O objetivo e o cruzamento que o contador faz na pratica: o faturamento
declarado no Simples Nacional bate com o que foi efetivamente emitido em
nota? A carga tributaria esta coerente? O RBT12 esta perto do limite?
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.api_key import api_key_dep
from app.core.database import get_db
from app.models import Company, DocumentoFiscal, Nfse, PgdasD
from app.models.documento_fiscal import TipoDocumento
from app.schemas.analise_fiscal import (
    AnaliseFiscalCompetencia,
    AnaliseFiscalInsight,
    AnaliseFiscalOut,
    AnaliseFiscalResumo,
)

router = APIRouter(prefix="/nfse", tags=["analise"])

LIMITE_SIMPLES = 4_800_000.0
TOLERANCIA_CONFORME = 5.0
TOLERANCIA_ATENCAO = 20.0


def _pct(parte: Optional[float], base: Optional[float]) -> Optional[float]:
    if parte is None or not base:
        return None
    return round((parte / base) * 100, 2)


def _status(declarado: Optional[float], emitido: float) -> str:
    if declarado is None:
        return "sem_pgdas"
    if emitido <= 0 and declarado <= 0:
        return "sem_movimento"
    if emitido <= 0:
        return "sem_nfse"

    divergencia = emitido - declarado
    if declarado <= 0:
        return "divergente"
    pct = abs(divergencia) / declarado * 100
    if pct <= TOLERANCIA_CONFORME:
        return "conforme"
    if pct <= TOLERANCIA_ATENCAO:
        return "atencao"
    return "divergente"


@router.get("/analise/fiscal", response_model=AnaliseFiscalOut)
def analise_fiscal(
    empresa_id: int = Query(..., description="ID da empresa"),
    competencia_inicio: Optional[str] = Query(None, description="Competencia inicial YYYY-MM"),
    competencia_fim: Optional[str] = Query(None, description="Competencia final YYYY-MM"),
    db: Session = Depends(get_db),
    _chave: str = Depends(api_key_dep),
):
    empresa = db.get(Company, empresa_id)
    if not empresa:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Empresa nao encontrada"
        )

    # PGDAS-D: pega a declaracao mais recente de cada competencia (retificadora
    # substitui a original).
    pgdas_por_competencia: dict[str, PgdasD] = {}
    for pgdas, periodo in (
        db.query(PgdasD, DocumentoFiscal.periodo)
        .join(DocumentoFiscal, PgdasD.documento_fiscal_id == DocumentoFiscal.id)
        .filter(
            DocumentoFiscal.empresa_id == empresa_id,
            DocumentoFiscal.tipo_documento == TipoDocumento.PGDAS_D,
            DocumentoFiscal.ativo.is_(True),
        )
        .all()
    ):
        atual = pgdas_por_competencia.get(periodo)
        chave = (pgdas.data_transmissao, pgdas.id)
        if atual is None or chave >= (atual.data_transmissao, atual.id):
            pgdas_por_competencia[periodo] = pgdas

    # NFS-e emitidas (prestado) por competencia.
    nfse_por_competencia: dict[str, float] = {
        periodo: float(total or 0)
        for periodo, total in (
            db.query(
                DocumentoFiscal.periodo,
                func.coalesce(func.sum(Nfse.valor_servico), 0),
            )
            .join(Nfse, Nfse.documento_fiscal_id == DocumentoFiscal.id)
            .filter(
                DocumentoFiscal.empresa_id == empresa_id,
                DocumentoFiscal.tipo_documento == TipoDocumento.NFSE,
                DocumentoFiscal.ativo.is_(True),
                func.lower(Nfse.role) == "prestado",
                Nfse.tipo_evento.is_(None),
                or_(
                    DocumentoFiscal.situacao.is_(None),
                    func.lower(DocumentoFiscal.situacao) != "cancelada",
                ),
            )
            .group_by(DocumentoFiscal.periodo)
            .all()
        )
    }

    competencias = sorted(
        {
            periodo
            for periodo in list(pgdas_por_competencia) + list(nfse_por_competencia)
            if periodo
            and (not competencia_inicio or periodo >= competencia_inicio)
            and (not competencia_fim or periodo <= competencia_fim)
        }
    )

    linhas: list[AnaliseFiscalCompetencia] = []
    declarada_total = 0.0
    emitida_total = 0.0
    das_total = 0.0
    com_pgdas = com_nfse = 0
    ultima: Optional[PgdasD] = None

    for periodo in competencias:
        pgdas = pgdas_por_competencia.get(periodo)
        emitido = nfse_por_competencia.get(periodo, 0.0)
        declarado = (
            float(pgdas.receita_bruta_total)
            if pgdas and pgdas.receita_bruta_total is not None
            else None
        )
        das = (
            float(pgdas.valor_total_das)
            if pgdas and pgdas.valor_total_das is not None
            else None
        )

        if declarado is not None:
            com_pgdas += 1
            declarada_total += declarado
        if emitido > 0:
            com_nfse += 1
            emitida_total += emitido
        if das:
            das_total += das

        divergencia = (
            round(emitido - declarado, 2)
            if declarado is not None and emitido > 0
            else None
        )

        linhas.append(
            AnaliseFiscalCompetencia(
                competencia=periodo,
                receita_pgdas=declarado,
                receita_nfse=round(emitido, 2),
                das=das,
                aliquota_efetiva=_pct(das, declarado),
                rbt12=float(pgdas.rbt12) if pgdas and pgdas.rbt12 is not None else None,
                anexo=pgdas.anexo if pgdas else None,
                regime=pgdas.regime_apuracao if pgdas else None,
                divergencia=divergencia,
                divergencia_pct=_pct(divergencia, declarado),
                status=_status(declarado, emitido),
            )
        )
        if pgdas and (ultima is None or periodo >= (ultima.periodo_apuracao or "")):
            ultima = pgdas

    divergencia_total = (
        round(emitida_total - declarada_total, 2)
        if (com_pgdas and com_nfse)
        else None
    )

    resumo = AnaliseFiscalResumo(
        competencias=len(linhas),
        com_pgdas=com_pgdas,
        com_nfse=com_nfse,
        receita_declarada=round(declarada_total, 2),
        receita_emitida=round(emitida_total, 2),
        das_total=round(das_total, 2),
        carga_tributaria=_pct(das_total, declarada_total),
        divergencia_total=divergencia_total,
        divergencia_pct=_pct(divergencia_total, declarada_total),
        rbt12_atual=float(ultima.rbt12) if ultima and ultima.rbt12 is not None else None,
        anexo_atual=ultima.anexo if ultima else None,
        limite_anual=LIMITE_SIMPLES,
        consumo_limite=_pct(
            float(ultima.rbt12) if ultima and ultima.rbt12 is not None else None,
            LIMITE_SIMPLES,
        ),
    )

    return AnaliseFiscalOut(
        empresa_id=empresa.id,
        empresa_nome=empresa.nome,
        cnpj=empresa.cnpj,
        competencias=linhas,
        resumo=resumo,
        insights=_insights(linhas, resumo),
    )


def _brl(valor: float) -> str:
    """1234.5 -> '1.234,50'."""
    return f"{valor:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def _insights(
    linhas: list[AnaliseFiscalCompetencia], resumo: AnaliseFiscalResumo
) -> list[AnaliseFiscalInsight]:
    """Frases curtas e acionaveis, no maximo quatro."""
    saida: list[AnaliseFiscalInsight] = []

    if not linhas:
        return [
            AnaliseFiscalInsight(
                tipo="info",
                texto="Sem PGDAS ou NFS-e no periodo. Sincronize o cofre e confira a janela de competencias.",
            )
        ]

    if resumo.com_pgdas == 0:
        saida.append(
            AnaliseFiscalInsight(
                tipo="atencao",
                texto="Nenhum PGDAS-D importado para esta empresa. Sem ele nao e possivel comparar o declarado com as notas.",
            )
        )

    divergentes = [
        linha
        for linha in linhas
        if linha.status == "divergente" and linha.divergencia is not None
    ]
    positivas = [linha for linha in divergentes if (linha.divergencia or 0) > 0]
    if positivas:
        total = sum(linha.divergencia or 0 for linha in positivas)
        saida.append(
            AnaliseFiscalInsight(
                tipo="alerta",
                texto=(
                    f"Em {len(positivas)} competencia(s) as NFS-e superam o PGDAS em "
                    f"R$ {_brl(total)}. Revise possivel receita nao declarada."
                ),
            )
        )

    negativas = [linha for linha in divergentes if (linha.divergencia or 0) < 0]
    if negativas:
        total = abs(sum(linha.divergencia or 0 for linha in negativas))
        saida.append(
            AnaliseFiscalInsight(
                tipo="atencao",
                texto=(
                    f"Em {len(negativas)} competencia(s) o PGDAS declara R$ {_brl(total)} "
                    "a mais que as notas emitidas. Pode haver receita sem nota ou notas nao importadas."
                ),
            )
        )

    sem_pgdas = [linha for linha in linhas if linha.status == "sem_pgdas"]
    if sem_pgdas and resumo.com_pgdas > 0:
        saida.append(
            AnaliseFiscalInsight(
                tipo="info",
                texto=f"{len(sem_pgdas)} competencia(s) tem NFS-e mas nao tem PGDAS importado.",
            )
        )

    if resumo.carga_tributaria is not None:
        carga = f"{resumo.carga_tributaria:.2f}".replace(".", ",")
        saida.append(
            AnaliseFiscalInsight(
                tipo="ok" if resumo.carga_tributaria <= 15 else "atencao",
                texto=f"Carga tributaria media de {carga}% (DAS sobre a receita declarada).",
            )
        )

    if (
        resumo.consumo_limite is not None
        and resumo.rbt12_atual is not None
        and resumo.consumo_limite >= 80
    ):
        consumo = f"{resumo.consumo_limite:.2f}".replace(".", ",")
        saida.append(
            AnaliseFiscalInsight(
                tipo="atencao",
                texto=(
                    f"RBT12 de R$ {_brl(resumo.rbt12_atual)} ja consome "
                    f"{consumo}% do limite anual do Simples."
                ),
            )
        )

    return saida[:4]
