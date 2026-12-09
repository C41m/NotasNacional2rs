"""Conexao com o Google Drive usada pelo cofre de documentos.

Guarda apenas o necessario para autenticar e localizar a pasta raiz. A chave da
conta de servico fica criptografada; a API nunca devolve o conteudo.
"""
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import relationship

from app.models.base import Base


class DriveConnection(Base):
    __tablename__ = "drive_connections"

    id = Column(Integer, primary_key=True)
    nome = Column(String(120), nullable=False, default="Google Drive")
    auth_type = Column(String(30), nullable=False, default="service_account")
    root_folder_id = Column(String(200), nullable=False)
    root_folder_name = Column(String(255), nullable=True)
    credentials_encrypted = Column(Text, nullable=False)
    account_email = Column(String(255), nullable=True)
    project_id = Column(String(255), nullable=True)

    ativo = Column(Boolean, nullable=False, default=True)
    last_tested_at = Column(DateTime(timezone=True), nullable=True)
    last_test_ok = Column(Boolean, nullable=True)
    last_error = Column(Text, nullable=True)

    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    criador = relationship("User")
