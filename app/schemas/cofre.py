"""Contratos do cofre de documentos."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class CofreJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    status: str
    fase: Optional[str] = None
    total_pastas: int = 0
    total_arquivos: int = 0
    total_pdfs: int = 0
    avaliados: int = 0
    processados: int = 0
    classificados: int = 0
    ignorados: int = 0
    erros: int = 0
    mensagem: Optional[str] = None
    iniciado_em: Optional[datetime] = None
    finalizado_em: Optional[datetime] = None


class CofreStatusOut(BaseModel):
    conectado: bool
    pasta_raiz: Optional[str] = None
    job: Optional[CofreJobOut] = None
    resumo: dict[str, int] = {}
    total: int = 0


class CofreArquivoOut(BaseModel):
    id: int
    nome: str
    pasta_caminho: Optional[str] = None
    status: str
    tipo_documento: Optional[str] = None
    cnpj: Optional[str] = None
    razao_social: Optional[str] = None
    empresa_id: Optional[int] = None
    empresa_nome: Optional[str] = None
    periodo: Optional[str] = None
    tamanho: Optional[int] = None
    texto_chars: Optional[int] = None
    documento_fiscal_id: Optional[int] = None
    pendencias: list[str] = []
    erro: Optional[str] = None
    modified_time: Optional[datetime] = None


class CofreArquivosOut(BaseModel):
    items: list[CofreArquivoOut]
    total: int
    page: int
    page_size: int
