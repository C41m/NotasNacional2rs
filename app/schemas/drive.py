"""Contratos da conexao com o Google Drive."""
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class DriveTestRequest(BaseModel):
    """Sem corpo, testa a conexao salva. Com credenciais, testa um rascunho."""

    credentials: dict[str, Any] | None = None
    root_folder_id: str | None = None


class DriveSaveRequest(BaseModel):
    credentials: dict[str, Any]
    root_folder_id: str
    nome: str | None = None


class DriveFolderOut(BaseModel):
    id: str
    nome: str


class DriveResumoOut(BaseModel):
    pastas: int
    pdfs: int
    outros: int


class DriveTestOut(BaseModel):
    ok: bool
    conta: str
    pasta: DriveFolderOut
    resumo: DriveResumoOut
    exemplos: list[str] = []


class DriveConnectionOut(BaseModel):
    conectado: bool
    nome: str | None = None
    auth_type: str | None = None
    root_folder_id: str | None = None
    root_folder_name: str | None = None
    account_email: str | None = None
    last_tested_at: datetime | None = None
    last_test_ok: bool | None = None
    last_error: str | None = None
