from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from enum import Enum


class UserRole(str, Enum):
    ADMIN = "admin"
    FUNCIONARIO = "funcionario"
    EMPRESA = "empresa"


class LoginRequest(BaseModel):
    """CNPJ (empresa) ou usuário (interno) + senha. E-mail não é aceito."""
    identifier: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=1)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


class FuncionarioCreate(BaseModel):
    nome: str = Field(..., min_length=2, max_length=255)
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-z0-9._-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class UserUpdate(BaseModel):
    nome: str | None = Field(None, min_length=2, max_length=255)
    username: str | None = Field(
        None, min_length=3, max_length=64, pattern=r"^[a-z0-9._-]+$"
    )
    is_active: bool | None = None


class TemporaryPasswordOut(BaseModel):
    temporary_password: str


class UserOut(BaseModel):
    id: int
    role: UserRole
    nome: str
    email: str | None = None
    username: str | None = None
    cnpj: str | None = None
    company_id: int | None = None
    must_change_password: bool
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
