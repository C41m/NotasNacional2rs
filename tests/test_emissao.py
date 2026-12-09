"""Solicitações de emissão de NFS-e: sugestões, validação e entrega da nota."""
import json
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
    Attachment, AuditLog, Base, Company, DocumentoFiscal, Message, Nfse,
    SolicitacaoEmissao, Ticket, User, UserSession,
)
from app.models.documento_fiscal import TipoDocumento

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Base.metadata.create_all(engine, tables=[
    Company.__table__, DocumentoFiscal.__table__, Nfse.__table__,
    User.__table__, UserSession.__table__, Ticket.__table__,
    SolicitacaoEmissao.__table__, Message.__table__, Attachment.__table__,
    AuditLog.__table__,
])
db = sessionmaker(bind=engine)()

empresa_a = Company(nome="Empresa A", cnpj="38039492000100")
empresa_b = Company(nome="Empresa B", cnpj="00000000000191")
db.add_all([empresa_a, empresa_b])
db.flush()


def nota(empresa, *, numero, cnpj, nome, descricao, codigo, iss="2"):
    doc = DocumentoFiscal(
        empresa_id=empresa.id, tipo_documento=TipoDocumento.NFSE,
        periodo="2026-11", ativo=True,
    )
    db.add(doc)
    db.flush()
    db.add(Nfse(
        documento_fiscal_id=doc.id, numero_nfse=numero, role="prestado",
        competencia="2026-11", data_emissao=None,
        cnpj_tomador=cnpj, razao_social_tomador=nome,
        inscricao_municipal_tomador="12345",
        descricao_servico=descricao, codigo_servico=codigo,
        aliquota_iss=5.0, iss_retido=iss,
    ))


nota(empresa_a, numero="A1", cnpj="11222333000181", nome="Cliente Alfa",
     descricao="Consultoria contábil mensal", codigo="17.01")
nota(empresa_a, numero="A2", cnpj="11222333000181", nome="Cliente Alfa",
     descricao="Assessoria fiscal", codigo="17.02")
nota(empresa_a, numero="A3", cnpj="52998224725", nome="Maria Cliente",
     descricao="Imposto de renda", codigo="17.03", iss="1")
nota(empresa_b, numero="B1", cnpj="11222333000181", nome="Cliente Alfa",
     descricao="Serviço de outra empresa", codigo="99.99")

db.add_all([
    User(
        role="empresa", nome="Cliente A", cnpj=empresa_a.cnpj,
        company_id=empresa_a.id, password_hash=hash_senha("senha1234"),
        must_change_password=False, is_active=True,
    ),
    User(
        role="empresa", nome="Cliente B", cnpj=empresa_b.cnpj,
        company_id=empresa_b.id, password_hash=hash_senha("senha1234"),
        must_change_password=False, is_active=True,
    ),
    User(
        role="admin", nome="Admin", username="admin",
        password_hash=hash_senha("senha1234"),
        must_change_password=False, is_active=True,
    ),
])
db.commit()
app.dependency_overrides[get_db] = lambda: db

PDF = b"%PDF-1.4\n%teste\n"
XML = b'<?xml version="1.0" encoding="UTF-8"?><NFSe/>'


def entrar(identifier: str) -> TestClient:
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"identifier": identifier, "password": "senha1234"})
    assert r.status_code == 200, r.text
    return cliente


def dados_emissao(**extra):
    dados = {
        "tomador_tipo": "PJ",
        "tomador_documento": "11222333000181",
        "tomador_nome": "Cliente Alfa",
        "tomador_im": "12345",
        "tomador_email": "financeiro@alfa.com.br",
        "tomador_telefone": "11999998888",
        "cep": "01310100",
        "logradouro": "Avenida Paulista",
        "numero": "1000",
        "complemento": "Sala 10",
        "bairro": "Bela Vista",
        "municipio": "São Paulo",
        "uf": "SP",
        "descricao_servico": "Consultoria contábil mensal",
        "valor_servico": "1500.50",
        "competencia": "2026-11",
        "iss_retido": False,
        "observacoes": "Emitir com urgência",
    }
    dados.update(extra)
    return dados


def criar(cliente: TestClient, **extra):
    return cliente.post(
        "/tickets/emissao",
        data={"dados": json.dumps(dados_emissao(**extra))},
    )


def test_sugestoes_de_tomadores_isoladas():
    cli_a = entrar("38039492000100")
    cli_b = entrar("00000000000191")

    r = cli_a.get("/tickets/emissao/tomadores")
    assert r.status_code == 200, r.text
    nomes = [item["tomador_nome"] for item in r.json()]
    assert "Cliente Alfa" in nomes
    assert "Maria Cliente" in nomes
    alfa = next(item for item in r.json() if item["tomador_nome"] == "Cliente Alfa")
    assert alfa["total_notas"] == 2
    assert alfa["tomador_documento"] == "11222333000181"
    assert alfa["tomador_tipo"] == "PJ"
    assert alfa["ultima_descricao_servico"] in (
        "Consultoria contábil mensal", "Assessoria fiscal"
    )
    assert "Serviço de outra empresa" not in r.text

    r = cli_a.get("/tickets/emissao/tomadores", params={"busca": "maria"})
    assert [item["tomador_tipo"] for item in r.json()] == ["PF"]

    r = cli_a.get("/tickets/emissao/tomadores", params={"busca": "11222333000181"})
    assert len(r.json()) == 1

    r = cli_b.get("/tickets/emissao/tomadores")
    assert [item["tomador_nome"] for item in r.json()] == ["Cliente Alfa"]
    assert r.json()[0]["ultima_descricao_servico"] == "Serviço de outra empresa"

    admin = entrar("admin")
    assert admin.get("/tickets/emissao/tomadores").status_code == 403


def test_validacoes_da_emissao():
    cli_a = entrar("38039492000100")

    assert criar(cli_a, tomador_documento="11111111111111").status_code == 422
    assert criar(cli_a, valor_servico="0").status_code == 422
    assert criar(cli_a, competencia="2026-13").status_code == 422
    assert criar(cli_a, cep="123").status_code == 422
    assert criar(cli_a, descricao_servico="abc").status_code == 422
    assert criar(cli_a, tomador_email="invalido").status_code == 422


def test_fluxo_de_emissao_com_nota_obrigatoria():
    cli_a = entrar("38039492000100")
    admin = entrar("admin")

    r = criar(cli_a)
    assert r.status_code == 201, r.text
    body = r.json()
    public_id = body["public_id"]
    assert body["tipo"] == "emissao_nfse"
    assert body["status"] == "aberta"
    assert body["assunto"].startswith("Emissão de NFS-e — Cliente Alfa")
    assert body["emissao"]["tomador_documento"] == "11222333000181"
    assert body["emissao"]["uf_prestacao"] == "SP"
    assert body["emissao"]["municipio_prestacao"] == "São Paulo"
    assert float(body["emissao"]["valor_servico"]) == 1500.5
    assert body["nota_entregue"] is False
    assert "Consultoria contábil mensal" in body["mensagens"][0]["corpo"]

    assert admin.get("/tickets/", params={"tipo": "emissao_nfse"}).json()["total"] == 1
    assert admin.get("/tickets/", params={"tipo": "duvida"}).json()["total"] == 0

    assert admin.patch(
        f"/tickets/{public_id}/status", json={"status": "em_atendimento"}
    ).status_code == 200

    # Mensagem de dúvida da equipe não exige anexo e libera a conversa.
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Confirma o valor?", "entrega_nota": "false"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "respondida"
    assert r.json()["nota_entregue"] is False

    # Entrega da nota exige PDF/XML.
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Segue a nota.", "entrega_nota": "true"},
    )
    assert r.status_code == 422

    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Segue a nota.", "entrega_nota": "true"},
        files=[("files", ("nota.pdf", PDF, "application/pdf"))],
    )
    assert r.status_code == 200, r.text
    assert r.json()["nota_entregue"] is True

    # A empresa pode responder sem anexo.
    r = cli_a.post(
        f"/tickets/{public_id}/messages", data={"corpo": "Recebido, obrigado."}
    )
    assert r.status_code == 200, r.text

    # Encerrar: como a nota já foi entregue, não precisa reanexar.
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Encerrando.", "encerrar": "true"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "encerrada"

    assert cli_a.post(
        f"/tickets/{public_id}/messages", data={"corpo": "Quero reabrir"}
    ).status_code == 422

    # Outra empresa não vê a solicitação.
    cli_b = entrar("00000000000191")
    assert cli_b.get(f"/tickets/{public_id}").status_code == 403


def test_encerrar_sem_nota_entregue_e_bloqueado():
    cli_a = entrar("38039492000100")
    admin = entrar("admin")

    r = criar(cli_a, descricao_servico="Locação de equipamentos", valor_servico="900.00")
    assert r.status_code == 201, r.text
    public_id = r.json()["public_id"]
    admin.patch(f"/tickets/{public_id}/status", json={"status": "em_atendimento"})

    # Nem o botão de status nem a resposta encerram uma emissão sem nota.
    assert admin.patch(
        f"/tickets/{public_id}/status", json={"status": "encerrada"}
    ).status_code == 422

    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Encerrando sem nota.", "encerrar": "true"},
    )
    assert r.status_code == 422

    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Segue a nota e encerro.", "encerrar": "true"},
        files=[("files", ("nota.xml", XML, "application/xml"))],
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "encerrada"
    assert r.json()["nota_entregue"] is True


if __name__ == "__main__":
    test_sugestoes_de_tomadores_isoladas()
    test_validacoes_da_emissao()
    test_fluxo_de_emissao_com_nota_obrigatoria()
    test_encerrar_sem_nota_entregue_e_bloqueado()
    print("test_emissao.py: OK")
