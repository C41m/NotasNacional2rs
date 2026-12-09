"""Fluxo HTTP de auth executavel com `python tests/test_auth_http.py`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.routers import auth as auth_router
from app.core.auth import hash_senha
from app.core.database import get_db
from app.main import app
from app.models import AuditLog, Base, Company, User, UserSession

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Base.metadata.create_all(
    engine,
    tables=[
        Company.__table__, User.__table__, UserSession.__table__, AuditLog.__table__
    ],
)
db = sessionmaker(bind=engine)()

empresa = Company(nome="Empresa HTTP", cnpj="11122233000144")
db.add(empresa)
db.flush()
db.add_all([
    User(
        role="funcionario", nome="Func", username="func",
        password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True,
    ),
    User(
        role="admin", nome="Admin", username="admin",
        password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True,
    ),
    User(
        role="empresa", nome="Cliente", cnpj="11122233000144", company_id=empresa.id,
        password_hash=hash_senha("senha1234"), must_change_password=True, is_active=True,
    ),
])
db.commit()

app.dependency_overrides[get_db] = lambda: db
# A suíte faz muitos logins seguidos; o limite de produção não deve interferir.
auth_router._LIMITE = 10_000
cliente = TestClient(app)


def test_login_interno_e_me():
    r = cliente.post("/auth/login", json={"identifier": "func", "password": "senha1234"})
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "funcionario"
    assert "2rs_session" in cliente.cookies
    assert cliente.get("/auth/me").status_code == 200


def test_login_empresa_e_troca_obrigatoria():
    r = cliente.post("/auth/login", json={"identifier": "11122233000144", "password": "senha1234"})
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True

    assert cliente.post(
        "/auth/change-password",
        json={"current_password": "senha1234", "new_password": "senha5678"},
    ).status_code == 200
    assert cliente.get("/auth/me").json()["must_change_password"] is False

    # CNPJ digitado com máscara deve autenticar da mesma forma.
    cliente.post("/auth/logout")
    r = cliente.post(
        "/auth/login", json={"identifier": "11.122.233/0001-44", "password": "senha5678"}
    )
    assert r.status_code == 200, r.text


def test_login_errado():
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "errada"}
    ).status_code == 401


def test_email_nao_e_credencial():
    assert cliente.post(
        "/auth/login", json={"identifier": "func@teste.com", "password": "senha1234"}
    ).status_code == 401


def test_logout():
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "senha1234"}
    ).status_code == 200
    assert cliente.post("/auth/logout").status_code == 204
    assert cliente.get("/auth/me").status_code == 401


def test_criacao_e_reset_de_funcionario():
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "senha1234"}
    ).status_code == 200
    assert cliente.post(
        "/users",
        json={"nome": "Novo", "username": "novo", "password": "senha1234"},
    ).status_code == 403

    assert cliente.post(
        "/auth/login", json={"identifier": "admin", "password": "senha1234"}
    ).status_code == 200
    r = cliente.post(
        "/users",
        json={"nome": "Novo", "username": "novo", "password": "senha1234"},
    )
    assert r.status_code == 201, r.text
    novo_id = r.json()["id"]

    r = cliente.post(f"/users/{novo_id}/reset-password")
    assert r.status_code == 200, r.text
    provisoria = r.json()["temporary_password"]
    cliente.post("/auth/logout")

    assert cliente.post(
        "/auth/login", json={"identifier": "novo", "password": "senha1234"}
    ).status_code == 401
    r = cliente.post(
        "/auth/login", json={"identifier": "novo", "password": provisoria}
    )
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True


def test_funcionario_nao_reseta_admin():
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "senha1234"}
    ).status_code == 200
    admin_id = db.query(User).filter(User.username == "admin").first().id
    r = cliente.post(f"/users/{admin_id}/reset-password")
    assert r.status_code == 403, r.text


def test_edicao_de_usuario():
    assert cliente.post(
        "/auth/login", json={"identifier": "admin", "password": "senha1234"}
    ).status_code == 200
    admin_id = db.query(User).filter(User.username == "admin").first().id

    # O admin não pode se desativar nem trocar o próprio login.
    assert cliente.patch(
        f"/users/{admin_id}", json={"is_active": False}
    ).status_code == 422
    assert cliente.patch(
        f"/users/{admin_id}", json={"username": "admin2"}
    ).status_code == 422

    r = cliente.post(
        "/users",
        json={"nome": "Editável 1", "username": "editavel1", "password": "senha1234"},
    )
    assert r.status_code == 201, r.text
    id1 = r.json()["id"]
    r = cliente.post(
        "/users",
        json={"nome": "Editável 2", "username": "editavel2", "password": "senha1234"},
    )
    assert r.status_code == 201, r.text
    id2 = r.json()["id"]

    # Funcionário não edita ninguém.
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "senha1234"}
    ).status_code == 200
    assert cliente.patch(
        f"/users/{id1}", json={"nome": "Tentativa"}
    ).status_code == 403

    assert cliente.post(
        "/auth/login", json={"identifier": "admin", "password": "senha1234"}
    ).status_code == 200
    r = cliente.patch(
        f"/users/{id1}", json={"nome": "Editado", "username": "editavel1.novo"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["nome"] == "Editado"
    assert r.json()["username"] == "editavel1.novo"

    # Usuário duplicado é rejeitado.
    assert cliente.patch(
        f"/users/{id1}", json={"username": "editavel2"}
    ).status_code == 409
    assert id2

    # O login antigo deixa de funcionar; o novo entra.
    cliente.post("/auth/logout")
    assert cliente.post(
        "/auth/login", json={"identifier": "editavel1", "password": "senha1234"}
    ).status_code == 401
    assert cliente.post(
        "/auth/login",
        json={"identifier": "editavel1.novo", "password": "senha1234"},
    ).status_code == 200
    cliente.post("/auth/logout")

    # Desativar encerra o acesso; reativar devolve.
    assert cliente.post(
        "/auth/login", json={"identifier": "admin", "password": "senha1234"}
    ).status_code == 200
    assert cliente.patch(
        f"/users/{id1}", json={"is_active": False}
    ).status_code == 200
    cliente.post("/auth/logout")
    assert cliente.post(
        "/auth/login",
        json={"identifier": "editavel1.novo", "password": "senha1234"},
    ).status_code == 401

    assert cliente.post(
        "/auth/login", json={"identifier": "admin", "password": "senha1234"}
    ).status_code == 200
    assert cliente.patch(
        f"/users/{id1}", json={"is_active": True}
    ).status_code == 200
    cliente.post("/auth/logout")
    assert cliente.post(
        "/auth/login",
        json={"identifier": "editavel1.novo", "password": "senha1234"},
    ).status_code == 200
    cliente.post("/auth/logout")


def test_listagem_de_usuarios_internos():
    # Empresa não pode listar usuários internos.
    assert cliente.post(
        "/auth/login", json={"identifier": "11122233000144", "password": "senha5678"}
    ).status_code == 200
    assert cliente.get("/users").status_code == 403

    # Funcionário pode consultar a lista (somente leitura).
    assert cliente.post(
        "/auth/login", json={"identifier": "func", "password": "senha1234"}
    ).status_code == 200
    r = cliente.get("/users")
    assert r.status_code == 200, r.text
    assert {u["role"] for u in r.json()} == {"admin", "funcionario"}

    # Busca por nome/usuário não traz contas de empresa.
    r = cliente.get("/users", params={"search": "admin"})
    assert r.status_code == 200, r.text
    assert [u["username"] for u in r.json()] == ["admin"]

    cliente.post("/auth/logout")


if __name__ == "__main__":
    test_login_interno_e_me()
    test_login_empresa_e_troca_obrigatoria()
    test_login_errado()
    test_email_nao_e_credencial()
    test_logout()
    test_funcionario_nao_reseta_admin()
    test_criacao_e_reset_de_funcionario()
    test_edicao_de_usuario()
    test_listagem_de_usuarios_internos()
    print("test_auth_http.py: OK")
