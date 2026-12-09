"""Gestão do login das empresas clientes (criar, redefinir e ativar/desativar)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.auth import hash_senha
from app.core.database import get_db
from app.main import app
from app.models import (
    AuditLog, Base, Certificate, Company, User, UserSession
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Base.metadata.create_all(engine, tables=[
    Company.__table__, Certificate.__table__, User.__table__,
    UserSession.__table__, AuditLog.__table__,
])
db = sessionmaker(bind=engine)()

empresa = Company(nome="Empresa Cliente", cnpj="38039492000100")
db.add(empresa)
db.flush()
db.add_all([
    User(
        role="admin", nome="Admin", username="admin",
        password_hash=hash_senha("senha1234"),
        must_change_password=False, is_active=True,
    ),
    User(
        role="funcionario", nome="Funcionário", username="func",
        password_hash=hash_senha("senha1234"),
        must_change_password=False, is_active=True,
    ),
])
db.commit()
app.dependency_overrides[get_db] = lambda: db


def entrar(identifier: str, senha: str = "senha1234") -> TestClient:
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"identifier": identifier, "password": senha})
    assert r.status_code == 200, r.text
    return cliente


def test_fluxo_de_acesso_da_empresa():
    admin = entrar("admin")
    funcionario = entrar("func")

    r = admin.get(f"/companies/{empresa.id}/access")
    assert r.status_code == 200, r.text
    assert r.json()["has_access"] is False

    # Funcionário não gerencia credenciais de cliente.
    assert funcionario.get(f"/companies/{empresa.id}/access").status_code == 403
    assert funcionario.post(f"/companies/{empresa.id}/access").status_code == 403

    r = admin.post(f"/companies/{empresa.id}/access")
    assert r.status_code == 201, r.text
    provisoria = r.json()["temporary_password"]
    user_id = r.json()["user_id"]
    assert r.json()["login"] == empresa.cnpj

    # Não cria duplicado.
    assert admin.post(f"/companies/{empresa.id}/access").status_code == 409

    r = admin.get(f"/companies/{empresa.id}/access")
    assert r.json() == {
        "has_access": True,
        "user_id": user_id,
        "login": empresa.cnpj,
        "is_active": True,
        "must_change_password": True,
        "created_at": r.json()["created_at"],
    }

    # A lista de empresas já traz a situação do acesso (sem N+1 na tela).
    item = next(
        c for c in admin.get("/companies/?limit=100").json()
        if c["id"] == empresa.id
    )
    assert item["has_access"] is True
    assert item["access_active"] is True
    assert item["access_must_change_password"] is True

    # A empresa entra com a senha provisória (e deve trocá-la).
    cliente = TestClient(app)
    r = cliente.post(
        "/auth/login",
        json={"identifier": empresa.cnpj, "password": provisoria},
    )
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True

    # Desativar encerra a sessão e bloqueia novo login.
    r = admin.patch(
        f"/companies/{empresa.id}/access", json={"is_active": False}
    )
    assert r.status_code == 200, r.text
    assert r.json()["is_active"] is False
    assert cliente.get("/auth/me").status_code == 401
    assert TestClient(app).post(
        "/auth/login",
        json={"identifier": empresa.cnpj, "password": provisoria},
    ).status_code == 401

    assert admin.patch(
        f"/companies/{empresa.id}/access", json={"is_active": True}
    ).status_code == 200

    # Redefinir invalida a senha anterior.
    r = admin.post(f"/companies/{empresa.id}/access/reset-password")
    assert r.status_code == 200, r.text
    nova = r.json()["temporary_password"]
    assert nova != provisoria

    assert TestClient(app).post(
        "/auth/login",
        json={"identifier": empresa.cnpj, "password": provisoria},
    ).status_code == 401
    assert TestClient(app).post(
        "/auth/login",
        json={"identifier": empresa.cnpj, "password": nova},
    ).status_code == 200


if __name__ == "__main__":
    test_fluxo_de_acesso_da_empresa()
    print("test_company_access.py: OK")
