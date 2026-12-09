"""Checks de ACL executaveis com `python tests/test_deps.py` (sem pytest)."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from starlette.requests import Request

from app.core.auth import hash_senha
from app.core.deps import SESSION_COOKIE, somente_interno, usuario_atual
from app.models import Base, Company, User, UserSession

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(
    engine, tables=[Company.__table__, User.__table__, UserSession.__table__]
)
db = sessionmaker(bind=engine)()

empresa = Company(nome="Empresa Teste", cnpj="12345678000195")
db.add(empresa)
db.flush()

interno = User(
    role="funcionario", nome="Func", username="func",
    password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True,
)
cliente = User(
    role="empresa", nome="Cliente", cnpj="12345678000195", company_id=empresa.id,
    password_hash=hash_senha("senha1234"), must_change_password=True, is_active=True,
)
db.add_all([interno, cliente])
db.flush()

sessao_interna = UserSession(
    token="token-interno", user_id=interno.id,
    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
)
sessao_cliente = UserSession(
    token="token-cliente", user_id=cliente.id,
    expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
)
sessao_expirada = UserSession(
    token="token-expirado", user_id=interno.id,
    expires_at=datetime.now(timezone.utc) - timedelta(hours=1),
)
db.add_all([sessao_interna, sessao_cliente, sessao_expirada])
db.commit()


def request_para(path: str, token: str | None) -> Request:
    headers = []
    if token:
        headers.append((b"cookie", f"{SESSION_COOKIE}={token}".encode()))
    return Request({
        "type": "http", "method": "GET", "path": path, "headers": headers,
        "query_string": b"", "scheme": "http", "server": ("test", 80),
        "client": ("127.0.0.1", 1),
    })


def codigo(fn, *args) -> int | None:
    try:
        fn(*args)
        return None
    except HTTPException as exc:
        return exc.status_code


def test_sem_sessao():
    assert codigo(usuario_atual, request_para("/companies", None), db) == 401


def test_sessao_expirada():
    assert codigo(usuario_atual, request_para("/companies", "token-expirado"), db) == 401


def test_troca_obrigatoria_bloqueia_mas_libera_rota_propria():
    assert codigo(usuario_atual, request_para("/companies", "token-cliente"), db) == 403
    user = usuario_atual(request_para("/auth/me", "token-cliente"), db)
    assert user.id == cliente.id


def test_empresa_nao_entra_em_rota_interna():
    user = usuario_atual(request_para("/auth/change-password", "token-cliente"), db)
    assert codigo(somente_interno, user) == 403


def test_interno_entra():
    user = usuario_atual(request_para("/notas", "token-interno"), db)
    assert somente_interno(user).id == interno.id


if __name__ == "__main__":
    test_sem_sessao()
    test_sessao_expirada()
    test_troca_obrigatoria_bloqueia_mas_libera_rota_propria()
    test_empresa_nao_entra_em_rota_interna()
    test_interno_entra()
    print("test_deps.py: OK")
