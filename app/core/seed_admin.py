"""Execução manual: `python -m app.core.seed_admin` com ADMIN_USERNAME/ADMIN_PASSWORD.

ADMIN_EMAIL ainda é aceito como compatibilidade: o usuário é a parte antes do @.
"""
import os

from app.core.auth import hash_senha
from app.core.database import SessionLocal
from app.models import User


def main() -> None:
    senha = os.getenv("ADMIN_PASSWORD")
    username = os.getenv("ADMIN_USERNAME")
    if not username:
        email = os.getenv("ADMIN_EMAIL") or ""
        username = email.split("@")[0] or None
    if not username or not senha:
        raise SystemExit("Defina ADMIN_USERNAME (ou ADMIN_EMAIL) e ADMIN_PASSWORD no ambiente")

    username = username.strip().lower()
    db = SessionLocal()
    try:
        usuario = db.query(User).filter(User.username == username).first()
        if usuario:
            usuario.role = "admin"
            usuario.password_hash = hash_senha(senha)
            usuario.must_change_password = False
            usuario.is_active = True
        else:
            db.add(User(
                role="admin", nome="Administrador", username=username,
                password_hash=hash_senha(senha),
                must_change_password=False, is_active=True,
            ))
        db.commit()
    finally:
        db.close()
    print("Admin configurado. Senha não exibida.")


if __name__ == "__main__":
    main()
