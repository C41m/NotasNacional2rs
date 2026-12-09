"""Compatibilidade: endpoints legados aceitam sessão (browser) ou X-API-Key (máquinas).

Antes, `Header(...)` obrigatório devolvia 422 quando o browser parou de enviar a chave.
Agora a autenticação real é a sessão em cookie; a chave continua válida apenas para
integrações máquina-a-máquina.
"""
import hmac

from fastapi import Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.deps import somente_interno, usuario_atual


def verify_api_key(
    request: Request,
    db: Session = Depends(get_db),
    x_api_key: str | None = Header(default=None),
) -> str:
    if (
        x_api_key
        and settings.DEEPSEEK_API_KEY
        and hmac.compare_digest(
            x_api_key.encode("utf-8"), settings.DEEPSEEK_API_KEY.encode("utf-8")
        )
    ):
        return x_api_key

    usuario = somente_interno(usuario_atual(request, db))
    return f"session:{usuario.id}"


api_key_dep = verify_api_key

__all__ = ["verify_api_key", "api_key_dep"]
