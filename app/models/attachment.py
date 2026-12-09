from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, String, func
from sqlalchemy.orm import relationship
from app.models.base import Base


class Attachment(Base):
    __tablename__ = "anexos"

    id = Column(Integer, primary_key=True)
    message_id = Column(
        Integer, ForeignKey("mensagens.id", ondelete="CASCADE"), nullable=False, index=True
    )
    nome_original = Column(String(255), nullable=False)
    content_type = Column(String(100), nullable=False)
    tamanho = Column(Integer, nullable=False)
    conteudo = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    message = relationship("Message", back_populates="attachments")
