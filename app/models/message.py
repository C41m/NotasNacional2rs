from sqlalchemy import Column, DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.orm import relationship
from app.models.base import Base


class Message(Base):
    __tablename__ = "mensagens"

    id = Column(Integer, primary_key=True)
    ticket_id = Column(
        Integer, ForeignKey("solicitacoes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    corpo = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    ticket = relationship("Ticket", back_populates="messages")
    author = relationship("User")
    attachments = relationship(
        "Attachment", back_populates="message", cascade="all, delete-orphan"
    )
