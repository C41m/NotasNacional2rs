"""Analise cruzada PGDAS-D x NFS-e."""
from typing import Optional

from pydantic import BaseModel


class AnaliseFiscalCompetencia(BaseModel):
    competencia: str
    receita_pgdas: Optional[float] = None
    receita_nfse: float = 0
    das: Optional[float] = None
    aliquota_efetiva: Optional[float] = None
    rbt12: Optional[float] = None
    anexo: Optional[str] = None
    regime: Optional[str] = None
    divergencia: Optional[float] = None
    divergencia_pct: Optional[float] = None
    status: str


class AnaliseFiscalResumo(BaseModel):
    competencias: int = 0
    com_pgdas: int = 0
    com_nfse: int = 0
    receita_declarada: float = 0
    receita_emitida: float = 0
    das_total: float = 0
    carga_tributaria: Optional[float] = None
    divergencia_total: Optional[float] = None
    divergencia_pct: Optional[float] = None
    rbt12_atual: Optional[float] = None
    anexo_atual: Optional[str] = None
    limite_anual: float = 4_800_000.0
    consumo_limite: Optional[float] = None


class AnaliseFiscalInsight(BaseModel):
    tipo: str
    texto: str


class AnaliseFiscalOut(BaseModel):
    empresa_id: int
    empresa_nome: str
    cnpj: str
    competencias: list[AnaliseFiscalCompetencia]
    resumo: AnaliseFiscalResumo
    insights: list[AnaliseFiscalInsight]
