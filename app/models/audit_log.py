from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String, func
from app.models.base import Base


class AuditLog(Base):
    __tablename__ = "auditoria_acessos"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    acao = Column(String(50), nullable=False, index=True)
    entidade = Column(String(50), nullable=False)
    entidade_id = Column(Integer, nullable=True)
    detalhes = Column(JSON, nullable=True)
    ip = Column(String(45), nullable=True)
    user_agent = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
