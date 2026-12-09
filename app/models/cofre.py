"""Indice e conteudo dos PDFs lidos do Drive (cofre de documentos).

O Drive e a origem; aqui fica a copia do arquivo com hash, o texto extraido e o
vinculo com o documento fiscal. A chave do indice e o ID do arquivo no Drive,
nunca o nome da pasta.
"""
import uuid

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from app.models.base import Base


class CofreJob(Base):
    __tablename__ = "cofre_jobs"

    id = Column(UUID(as_uuid=False), primary_key=True, default=lambda: str(uuid.uuid4()))
    status = Column(String(20), nullable=False, default="queued")
    fase = Column(String(20), nullable=True)
    total_pastas = Column(Integer, nullable=False, default=0)
    total_arquivos = Column(Integer, nullable=False, default=0)
    total_pdfs = Column(Integer, nullable=False, default=0)
    avaliados = Column(Integer, nullable=False, default=0)
    processados = Column(Integer, nullable=False, default=0)
    classificados = Column(Integer, nullable=False, default=0)
    ignorados = Column(Integer, nullable=False, default=0)
    erros = Column(Integer, nullable=False, default=0)
    mensagem = Column(Text, nullable=True)
    iniciado_em = Column(DateTime(timezone=True), nullable=True)
    finalizado_em = Column(DateTime(timezone=True), nullable=True)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    criador = relationship("User")


class CofreArquivo(Base):
    __tablename__ = "cofre_arquivos"

    id = Column(Integer, primary_key=True)
    drive_file_id = Column(String(200), nullable=False, unique=True, index=True)
    drive_connection_id = Column(
        Integer, ForeignKey("drive_connections.id", ondelete="SET NULL"), nullable=True
    )

    pasta_id = Column(String(200), nullable=True, index=True)
    pasta_caminho = Column(String(1000), nullable=True)
    nome = Column(String(500), nullable=False)
    mime = Column(String(120), nullable=True)
    tamanho = Column(BigInteger, nullable=True)
    md5 = Column(String(64), nullable=True)
    modified_time = Column(DateTime(timezone=True), nullable=True)

    status = Column(String(30), nullable=False, default="pendente", index=True)
    tipo_documento = Column(String(20), nullable=True)
    cnpj = Column(String(14), nullable=True, index=True)
    empresa_id = Column(Integer, ForeignKey("companies.id"), nullable=True, index=True)
    periodo = Column(String(7), nullable=True, index=True)
    documento_fiscal_id = Column(
        Integer, ForeignKey("documentos_fiscais.id", ondelete="SET NULL"), nullable=True
    )

    texto = Column(Text, nullable=True)
    texto_chars = Column(Integer, nullable=True)
    conteudo_hash = Column(String(64), nullable=True)
    conteudo_bytes = Column(BigInteger, nullable=True)
    extraido = Column(Text, nullable=True)
    pendencias = Column(Text, nullable=True)
    erro = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    conteudo = relationship(
        "CofreArquivoConteudo",
        back_populates="arquivo",
        uselist=False,
        cascade="all, delete-orphan",
    )
    empresa = relationship("Company")
    documento_fiscal = relationship("DocumentoFiscal")


class CofreArquivoConteudo(Base):
    __tablename__ = "cofre_arquivo_conteudo"

    arquivo_id = Column(
        Integer,
        ForeignKey("cofre_arquivos.id", ondelete="CASCADE"),
        primary_key=True,
    )
    conteudo = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    arquivo = relationship("CofreArquivo", back_populates="conteudo")
