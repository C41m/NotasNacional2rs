"""Isolamento da conta de empresa: dados próprios e bloqueio de rotas internas."""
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
from app.models import AuditLog, Base, Company, DocumentoFiscal, User, UserSession
from app.models.documento_fiscal import TipoDocumento
from app.models.nfse import Nfse

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
tabelas = [
    Company.__table__, DocumentoFiscal.__table__, Nfse.__table__, User.__table__,
    UserSession.__table__, AuditLog.__table__,
]
Base.metadata.create_all(engine, tables=tabelas)
db = sessionmaker(bind=engine)()

empresa_a = Company(nome="Empresa A", cnpj="11111111000111")
empresa_b = Company(nome="Empresa B", cnpj="22222222000122")
db.add_all([empresa_a, empresa_b])
db.flush()

for emp, numero in ((empresa_a, "A1"), (empresa_b, "B1")):
    doc = DocumentoFiscal(
        empresa_id=emp.id, tipo_documento=TipoDocumento.NFSE, periodo="2026-10", ativo=True
    )
    db.add(doc)
    db.flush()
    db.add(Nfse(
        documento_fiscal_id=doc.id, competencia="2026-10", numero_nfse=numero,
        valor_servico=100.0, valor_iss=5.0, role="prestado",
    ))

db.add_all([
    User(
        role="empresa", nome="Cliente A", cnpj="11111111000111", company_id=empresa_a.id,
        password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True,
    ),
    User(
        role="admin", nome="Admin", username="admin",
        password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True,
    ),
])
db.commit()

app.dependency_overrides[get_db] = lambda: db


def cliente_logado(identifier: str) -> TestClient:
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"identifier": identifier, "password": "senha1234"})
    assert r.status_code == 200, r.text
    return cliente


def test_empresa_ve_apenas_seus_dados():
    cliente = cliente_logado("11111111000111")
    r = cliente.get("/painel/resumo", params={"empresa_id": empresa_b.id})
    assert r.status_code == 200, r.text
    assert r.json()["total_notas"] == 1

    r = cliente.get("/painel/notas", params={"empresa_id": empresa_b.id})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1
    assert "B1" not in r.text
    assert "A1" in r.text

    r = cliente.get("/painel/documentos", params={"empresa_id": empresa_b.id})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1

    r = cliente.get("/painel/series", params={"empresa_id": empresa_b.id})
    assert r.status_code == 200, r.text
    assert sum(item["total_notas"] for item in r.json()) == 1


def test_empresa_nao_acessa_rotas_internas():
    cliente = cliente_logado("11111111000111")
    assert cliente.get("/companies/").status_code == 403
    assert cliente.get("/nfse/notas").status_code == 403
    assert cliente.get("/auditoria/periodos").status_code == 403
    assert cliente.get("/documentos/").status_code == 403


def test_interno_nao_acessa_painel_de_empresa():
    cliente = cliente_logado("admin")
    assert cliente.get("/painel/resumo").status_code == 403


def test_empresa_nao_baixa_pdf_de_outra_empresa():
    nota_b = db.query(Nfse).filter(Nfse.numero_nfse == "B1").first()
    cliente = cliente_logado("11111111000111")
    # A checagem de propriedade acontece antes de gerar o PDF.
    assert cliente.get(f"/painel/notas/{nota_b.id}/danfse").status_code == 404
    assert cliente_logado("admin").get(f"/painel/notas/{nota_b.id}/danfse").status_code == 403


if __name__ == "__main__":
    test_empresa_ve_apenas_seus_dados()
    test_empresa_nao_baixa_pdf_de_outra_empresa()
    test_empresa_nao_acessa_rotas_internas()
    test_interno_nao_acessa_painel_de_empresa()
    print("test_isolamento.py: OK")
