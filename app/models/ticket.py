import uuid

from sqlalchemy import (
    Boolean, Column, DateTime, ForeignKey, Integer, Numeric, String, Text, func
)
from sqlalchemy.orm import relationship
from app.models.base import Base


class Ticket(Base):
    __tablename__ = "solicitacoes"

    id = Column(Integer, primary_key=True, index=True)
    # Identificador público usado em URLs; o id numérico fica só no banco/auditoria.
    public_id = Column(
        String(36), nullable=False, unique=True, index=True,
        default=lambda: str(uuid.uuid4()),
    )
    company_id = Column(Integer, ForeignKey("companies.id"), nullable=False, index=True)
    assunto = Column(String(255), nullable=False)
    # duvida | emissao_nfse — o fluxo de emissão tem dados estruturados e
    # exige a nota anexada na resposta da equipe.
    tipo = Column(String(20), nullable=False, default="duvida", server_default="duvida")
    status = Column(String(20), nullable=False, default="aberta", server_default="aberta")
    created_by_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    viewed_at_internal = Column(DateTime(timezone=True), nullable=True)
    viewed_at_company = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    company = relationship("Company")
    creator = relationship("User")
    messages = relationship(
        "Message",
        back_populates="ticket",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )
    emissao = relationship(
        "SolicitacaoEmissao",
        back_populates="ticket",
        cascade="all, delete-orphan",
        uselist=False,
    )


class SolicitacaoEmissao(Base):
    """Dados do pedido de emissão de NFS-e informados pela empresa."""

    __tablename__ = "solicitacao_emissao"

    ticket_id = Column(
        Integer,
        ForeignKey("solicitacoes.id", ondelete="CASCADE"),
        primary_key=True,
    )

    tomador_tipo = Column(String(2), nullable=False)          # PJ | PF
    tomador_documento = Column(String(14), nullable=False)
    tomador_nome = Column(String(255), nullable=False)
    tomador_im = Column(String(20), nullable=True)
    tomador_email = Column(String(255), nullable=True)
    tomador_telefone = Column(String(20), nullable=True)

    cep = Column(String(8), nullable=False)
    logradouro = Column(String(255), nullable=False)
    numero = Column(String(20), nullable=False)
    complemento = Column(String(120), nullable=True)
    bairro = Column(String(120), nullable=False)
    municipio = Column(String(150), nullable=False)
    uf = Column(String(2), nullable=False)

    descricao_servico = Column(Text, nullable=False)
    valor_servico = Column(Numeric(15, 2), nullable=False)
    competencia = Column(String(7), nullable=False)            # AAAA-MM
    municipio_prestacao = Column(String(150), nullable=True)
    uf_prestacao = Column(String(2), nullable=True)
    iss_retido = Column(Boolean, nullable=True)
    observacoes = Column(Text, nullable=True)

    ticket = relationship("Ticket", back_populates="emissao")
