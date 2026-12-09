"""Senhas e tokens de sessao usando apenas a biblioteca padrao."""
import base64
import hashlib
import hmac
import secrets

from fastapi import HTTPException, status

ITERACOES_PBKDF2 = 600_000
ALGORITMO = "pbkdf2_sha256"
SENHA_MINIMA = 8


def validar_forca_senha(senha: str, identificador: str = "") -> None:
    """Rejeita senhas curtas ou iguais ao e-mail/CNPJ de login.

    Levanta ValueError com mensagem pronta para o usuário.
    """
    if len(senha) < SENHA_MINIMA:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"A senha deve ter pelo menos {SENHA_MINIMA} caracteres",
        )
    digits = "".join(filter(str.isdigit, identificador))
    if senha == identificador or (len(digits) == 14 and senha == digits):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A senha não pode ser igual ao seu identificador de acesso",
        )


def hash_senha(senha: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt, ITERACOES_PBKDF2)
    return "$".join([
        ALGORITMO,
        str(ITERACOES_PBKDF2),
        base64.b64encode(salt).decode("ascii"),
        base64.b64encode(digest).decode("ascii"),
    ])


def verificar_senha(senha: str, armazenado: str) -> bool:
    try:
        algoritmo, iteracoes, salt_b64, digest_b64 = armazenado.split("$")
        if algoritmo != ALGORITMO:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", senha.encode("utf-8"), base64.b64decode(salt_b64), int(iteracoes)
        )
        return hmac.compare_digest(digest, base64.b64decode(digest_b64))
    except (ValueError, TypeError):
        return False


def nova_sessao() -> str:
    """Token opaco de 43 caracteres (32 bytes em base64url)."""
    return secrets.token_urlsafe(32)
