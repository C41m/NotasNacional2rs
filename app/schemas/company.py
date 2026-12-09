from pydantic import BaseModel, Field, ConfigDict
from app.utils.cnpj import CNPJ
from datetime import datetime

class CompanyBase(BaseModel):
    nome: str = Field(..., max_length=255)
    cnpj: CNPJ
    id_dominio: int | None = Field(None, description="ID do domínio (opcional)")

class CompanyCreate(CompanyBase):
    pfx_base64: str = Field(
        ..., max_length=200_000, description="PFX certificate in base64"
    )
    password: str = Field(..., min_length=1, max_length=128)

class CompanyUpdate(BaseModel):
    nome: str | None = Field(None, max_length=255)
    pfx_base64: str | None = Field(None, max_length=200_000)
    password: str | None = Field(None, min_length=1, max_length=128)
    id_dominio: int | None = None

class CompanyOut(CompanyBase):
    id: int
    created_at: datetime
    updated_at: datetime
    validade_cert: datetime | None = None
    has_access: bool = False
    access_active: bool | None = None
    access_must_change_password: bool | None = None

    model_config = ConfigDict(from_attributes=True)


class CompanyCreatedOut(CompanyOut):
    """Retornada na criação: contém a senha provisória da conta da empresa."""
    temporary_password: str


class CompanyAccessOut(BaseModel):
    has_access: bool
    user_id: int | None = None
    login: str | None = None
    is_active: bool | None = None
    must_change_password: bool | None = None
    created_at: datetime | None = None


class CompanyAccessUpdate(BaseModel):
    is_active: bool


class CompanyAccessPasswordOut(BaseModel):
    user_id: int
    login: str
    temporary_password: str
