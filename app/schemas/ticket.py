import re
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional

from pydantic import (
    BaseModel, ConfigDict, Field, ValidationInfo, field_validator,
    model_validator,
)

from app.core.documentos import apenas_digitos, validar_documento


class AnexoOut(BaseModel):
    id: int
    nome_original: str
    content_type: str
    tamanho: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MensagemOut(BaseModel):
    autor_id: int
    autor_nome: Optional[str] = None
    corpo: str
    created_at: datetime
    anexos: list[AnexoOut] = []

    model_config = ConfigDict(from_attributes=True)


class EmissaoOut(BaseModel):
    tomador_tipo: str
    tomador_documento: str
    tomador_nome: str
    tomador_im: Optional[str] = None
    tomador_email: Optional[str] = None
    tomador_telefone: Optional[str] = None
    cep: str
    logradouro: str
    numero: str
    complemento: Optional[str] = None
    bairro: str
    municipio: str
    uf: str
    descricao_servico: str
    valor_servico: Decimal
    competencia: str
    municipio_prestacao: Optional[str] = None
    uf_prestacao: Optional[str] = None
    iss_retido: Optional[bool] = None
    observacoes: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class SolicitacaoOut(BaseModel):
    public_id: str
    empresa_id: int
    empresa_nome: Optional[str] = None
    assunto: str
    tipo: str = "duvida"
    status: str
    criado_por_id: int
    criado_por_nome: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    nao_lidas: bool = False
    ultima_mensagem_em: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class SolicitacaoDetailOut(SolicitacaoOut):
    acoes: list[str] = []
    mensagens: list[MensagemOut] = []
    emissao: Optional[EmissaoOut] = None
    # True quando alguma resposta da equipe interna trouxe PDF/XML (a nota).
    nota_entregue: bool = False


class TomadorSugestao(BaseModel):
    """Tomador recorrente extraído das NFS-e já emitidas pela empresa."""

    tomador_tipo: str
    tomador_documento: str
    tomador_nome: str
    tomador_im: Optional[str] = None
    total_notas: int = 0
    ultima_emissao: Optional[datetime] = None
    ultima_descricao_servico: Optional[str] = None
    ultimo_codigo_servico: Optional[str] = None
    aliquota_iss: Optional[float] = None
    iss_retido: Optional[bool] = None


class ContadorNaoLidas(BaseModel):
    """Total de solicitações com mensagem não lida para o usuário atual."""
    total: int


LIMITE_CORPO = 2000


class SolicitacaoCreate(BaseModel):
    assunto: str = Field(..., min_length=3, max_length=255)
    corpo: str = Field(..., min_length=1, max_length=LIMITE_CORPO)


class SolicitacaoEmissaoCreate(BaseModel):
    """Dados que a empresa informa para a equipe emitir a NFS-e."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    tomador_tipo: Literal["PJ", "PF"] = "PJ"
    tomador_documento: str
    tomador_nome: str = Field(..., min_length=2, max_length=255)
    tomador_im: Optional[str] = Field(None, max_length=20)
    tomador_email: Optional[str] = Field(None, max_length=255)
    tomador_telefone: Optional[str] = Field(None, max_length=20)

    cep: str
    logradouro: str = Field(..., min_length=2, max_length=255)
    numero: str = Field(..., min_length=1, max_length=20)
    complemento: Optional[str] = Field(None, max_length=120)
    bairro: str = Field(..., min_length=1, max_length=120)
    municipio: str = Field(..., min_length=2, max_length=150)
    uf: str = Field(..., min_length=2, max_length=2)

    descricao_servico: str = Field(..., min_length=5, max_length=2000)
    valor_servico: Decimal = Field(..., gt=0, max_digits=15, decimal_places=2)
    competencia: str = Field(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    municipio_prestacao: Optional[str] = Field(None, max_length=150)
    uf_prestacao: Optional[str] = Field(None, max_length=2)
    iss_retido: Optional[bool] = None
    observacoes: Optional[str] = Field(None, max_length=2000)

    @field_validator("tomador_documento")
    @classmethod
    def validar_documento_tomador(cls, valor: str, info: ValidationInfo) -> str:
        documento = apenas_digitos(valor)
        tipo = info.data.get("tomador_tipo", "PJ")
        esperado = 14 if tipo == "PJ" else 11
        if len(documento) != esperado:
            raise ValueError(
                "CNPJ deve ter 14 dígitos" if tipo == "PJ" else "CPF deve ter 11 dígitos"
            )
        if not validar_documento(tipo, documento):
            raise ValueError("CNPJ inválido" if tipo == "PJ" else "CPF inválido")
        return documento

    @field_validator("cep")
    @classmethod
    def validar_cep(cls, valor: str) -> str:
        cep = apenas_digitos(valor)
        if len(cep) != 8:
            raise ValueError("CEP deve ter 8 dígitos")
        return cep

    @field_validator("tomador_email")
    @classmethod
    def validar_email(cls, valor: Optional[str]) -> Optional[str]:
        if not valor:
            return None
        if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", valor):
            raise ValueError("E-mail inválido")
        return valor

    @field_validator("tomador_telefone")
    @classmethod
    def normalizar_telefone(cls, valor: Optional[str]) -> Optional[str]:
        if not valor:
            return None
        digitos = apenas_digitos(valor)
        if len(digitos) < 10 or len(digitos) > 11:
            raise ValueError("Telefone deve ter DDD + número")
        return digitos

    @field_validator("uf", "uf_prestacao")
    @classmethod
    def validar_uf(cls, valor: Optional[str]) -> Optional[str]:
        if not valor:
            return None
        uf = valor.upper()
        if not re.match(r"^[A-Z]{2}$", uf):
            raise ValueError("UF inválida")
        return uf

    @field_validator("tomador_im", "complemento", "municipio_prestacao", "observacoes")
    @classmethod
    def vazio_para_none(cls, valor: Optional[str]) -> Optional[str]:
        return valor or None

    @model_validator(mode="after")
    def preencher_local_prestacao(self):
        """Sem local explícito, o ISSQN incide no município do tomador."""
        if not self.municipio_prestacao:
            self.municipio_prestacao = self.municipio
        if not self.uf_prestacao:
            self.uf_prestacao = self.uf
        return self


class MensagemCreate(BaseModel):
    corpo: str = Field(..., min_length=1, max_length=LIMITE_CORPO)


class StatusUpdate(BaseModel):
    status: str = Field(..., min_length=3, max_length=20)
