from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import relationship
from app.models.base import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String(20), nullable=False, index=True)
    nome = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True, unique=True, index=True)
    username = Column(String(64), nullable=True, unique=True, index=True)
    cnpj = Column(String(14), nullable=True, unique=True, index=True)
    company_id = Column(
        Integer, ForeignKey("companies.id"), nullable=True, unique=True, index=True
    )
    password_hash = Column(String(255), nullable=False)
    must_change_password = Column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now())

    company = relationship("Company")
