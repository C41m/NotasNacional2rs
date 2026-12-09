"""Fluxo de solicitações: criação, estados, anexos, isolamento e auditoria."""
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
    Attachment, AuditLog, Base, Company, Message, SolicitacaoEmissao, Ticket,
    User, UserSession,
)

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
Base.metadata.create_all(engine, tables=[
    Company.__table__, User.__table__, UserSession.__table__, Ticket.__table__,
    SolicitacaoEmissao.__table__, Message.__table__, Attachment.__table__,
    AuditLog.__table__,
])
db = sessionmaker(bind=engine)()

a = Company(nome="Empresa A", cnpj="11111111000111")
b = Company(nome="Empresa B", cnpj="22222222000122")
db.add_all([a, b])
db.flush()
db.add_all([
    User(role="empresa", nome="Cliente A", cnpj=a.cnpj, company_id=a.id,
         password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True),
    User(role="empresa", nome="Cliente B", cnpj=b.cnpj, company_id=b.id,
         password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True),
    User(role="admin", nome="Admin", username="admin",
         password_hash=hash_senha("senha1234"), must_change_password=False, is_active=True),
])
db.commit()
app.dependency_overrides[get_db] = lambda: db


def entrar(identifier: str) -> TestClient:
    cliente = TestClient(app)
    r = cliente.post("/auth/login", json={"identifier": identifier, "password": "senha1234"})
    assert r.status_code == 200, r.text
    return cliente


def test_fluxo_completo():
    cli_a = entrar("11111111000111")
    cli_b = entrar("22222222000122")
    admin = entrar("admin")

    r = cli_a.post(
        "/tickets/",
        data={"assunto": "Dúvida NFSe", "corpo": "Olá, preciso de ajuda."},
        files=[("files", ("inicial.txt", b"anexo-inicial", "text/plain"))],
    )
    assert r.status_code == 201, r.text
    assert "id" not in r.json()
    assert "solicitacao_id" not in r.json()["mensagens"][0]
    public_id = r.json()["public_id"]
    assert r.json()["status"] == "aberta"
    assert r.json()["acoes"] == []  # empresa não assume na abertura
    assert len(r.json()["mensagens"][0]["anexos"]) == 1

    r = admin.get(f"/tickets/{public_id}")
    assert r.json()["acoes"] == ["em_atendimento"]

    assert admin.get("/tickets/").json()["total"] == 1
    assert cli_b.get("/tickets/").json()["total"] == 0
    assert cli_b.get(f"/tickets/{public_id}").status_code == 403

    assert admin.patch(
        f"/tickets/{public_id}/status", json={"status": "encerrada"}
    ).status_code == 422
    # Equipe não responde antes de assumir.
    assert admin.post(
        f"/tickets/{public_id}/messages", data={"corpo": "Sem assumir"}
    ).status_code == 422

    r = admin.patch(f"/tickets/{public_id}/status", json={"status": "em_atendimento"})
    assert r.status_code == 200, r.text

    # A resposta da equipe já conclui o atendimento.
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Resposta da equipe."},
        files=[("files", ("nota.txt", b"conteudo-do-anexo", "text/plain"))],
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "respondida"
    anexos = r.json()["mensagens"][-1]["anexos"]
    assert len(anexos) == 1
    anexo_id = anexos[0]["id"]

    # A empresa pode responder mesmo com status respondida.
    r = cli_a.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Segue o arquivo."},
    )
    assert r.status_code == 200, r.text

    assert admin.get("/tickets/").json()["items"][0]["nao_lidas"] is True
    assert admin.get(f"/tickets/{public_id}").status_code == 200
    assert admin.get("/tickets/").json()["items"][0]["nao_lidas"] is False

    r = admin.get(f"/tickets/{public_id}/attachments/{anexo_id}/download")
    assert r.status_code == 200 and r.content == b"conteudo-do-anexo"

    # Empresa não reabre: respondida não volta para aberta.
    r = cli_a.patch(f"/tickets/{public_id}/status", json={"status": "aberta"})
    assert r.status_code == 422
    detalhe = admin.get(f"/tickets/{public_id}").json()
    assert detalhe["status"] == "respondida"
    assert detalhe["acoes"] == ["encerrada"]

    r = cli_a.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Arquivo grande"},
        files=[("files", ("grande.txt", b"x" * (3 * 1024 * 1024 + 1), "text/plain"))],
    )
    assert r.status_code == 413

    eventos = [row.acao for row in db.query(AuditLog).all()]
    for evento in ("solicitacao_criada", "status_alterado", "mensagem_enviada", "anexo_baixado"):
        assert evento in eventos


def test_responder_e_encerrar():
    cli = entrar("11111111000111")
    admin = entrar("admin")

    r = cli.post("/tickets/", data={"assunto": "Encerrar junto", "corpo": "Pode encerrar?"})
    assert r.status_code == 201, r.text
    public_id = r.json()["public_id"]

    # Empresa não responde antes de a equipe responder.
    r = cli.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "msg", "encerrar": "true"},
    )
    assert r.status_code == 422

    admin.patch(f"/tickets/{public_id}/status", json={"status": "em_atendimento"})
    # Ainda em atendimento, a empresa também não responde.
    assert cli.post(
        f"/tickets/{public_id}/messages", data={"corpo": "ainda não"}
    ).status_code == 422

    # Responder e encerrar em um único envio: em_atendimento -> encerrada.
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "Resolvido, encerrando.", "encerrar": "true"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "encerrada"
    assert r.json()["mensagens"][-1]["corpo"] == "Resolvido, encerrando."

    # Auditoria registra mensagem e troca de status juntas.
    acoes = [row.acao for row in db.query(AuditLog).all()]
    assert "mensagem_enviada" in acoes
    mudancas = [row for row in db.query(AuditLog).all()
                if row.acao == "status_alterado" and row.detalhes]
    assert any(
        m.detalhes.get("de") == "em_atendimento" and m.detalhes.get("para") == "encerrada"
        for m in mudancas
    )

    # Depois de encerrada, ninguém responde e a empresa não reabre.
    assert admin.post(
        f"/tickets/{public_id}/messages", data={"corpo": "depois", "encerrar": "true"}
    ).status_code == 422
    assert cli.post(
        f"/tickets/{public_id}/messages", data={"corpo": "empresa em encerrada"}
    ).status_code == 422
    r = cli.patch(f"/tickets/{public_id}/status", json={"status": "aberta"})
    assert r.status_code == 422

    # "Responder e encerrar" também funciona a partir de respondida (novo ticket).
    r = cli.post(
        "/tickets/", data={"assunto": "Encerrar de respondida", "corpo": "Outro fluxo"}
    )
    assert r.status_code == 201, r.text
    public_id = r.json()["public_id"]
    assert admin.patch(
        f"/tickets/{public_id}/status", json={"status": "em_atendimento"}
    ).status_code == 200
    r = admin.post(f"/tickets/{public_id}/messages", data={"corpo": "ok"})
    assert r.json()["status"] == "respondida"
    r = admin.post(
        f"/tickets/{public_id}/messages",
        data={"corpo": "encerrando agora", "encerrar": "true"},
    )
    assert r.status_code == 200 and r.json()["status"] == "encerrada"


def test_ordenacao_por_assunto():
    cli = entrar("11111111000111")
    for assunto in ("B - segundo", "A - primeiro"):
        assert cli.post(
            "/tickets/", data={"assunto": assunto, "corpo": "mensagem"}
        ).status_code == 201
    r = cli.get("/tickets/?ordenar_por=assunto&direcao=asc")
    assert r.status_code == 200, r.text
    assuntos = [item["assunto"] for item in r.json()["items"]]
    assert assuntos == sorted(assuntos)


def test_interno_nao_cria_solicitacao():
    admin = entrar("admin")
    r = admin.post("/tickets/", data={"assunto": "Teste interno", "corpo": "corpo"})
    assert r.status_code == 403, r.text


def test_contador_de_nao_lidas():
    cli_a = entrar("11111111000111")
    cli_b = entrar("22222222000122")
    admin = entrar("admin")

    base_admin = admin.get("/tickets/nao-lidas/count").json()["total"]
    base_a = cli_a.get("/tickets/nao-lidas/count").json()["total"]
    base_b = cli_b.get("/tickets/nao-lidas/count").json()["total"]

    r = cli_a.post("/tickets/", data={"assunto": "Contador", "corpo": "Abrindo"})
    assert r.status_code == 201, r.text
    public_id = r.json()["public_id"]

    # Mensagem da empresa torna a solicitação não lida para a equipe,
    # mas não para a própria empresa nem para outra empresa.
    assert admin.get("/tickets/nao-lidas/count").json()["total"] == base_admin + 1
    assert cli_a.get("/tickets/nao-lidas/count").json()["total"] == base_a
    assert cli_b.get("/tickets/nao-lidas/count").json()["total"] == base_b

    # Abrir o detalhe marca como lido para o perfil que abriu.
    assert admin.get(f"/tickets/{public_id}").status_code == 200
    assert admin.get("/tickets/nao-lidas/count").json()["total"] == base_admin

    admin.patch(f"/tickets/{public_id}/status", json={"status": "em_atendimento"})
    assert admin.post(
        f"/tickets/{public_id}/messages", data={"corpo": "Resposta"}
    ).status_code == 200
    assert cli_a.get("/tickets/nao-lidas/count").json()["total"] == base_a + 1
    assert cli_a.get(f"/tickets/{public_id}").status_code == 200
    assert cli_a.get("/tickets/nao-lidas/count").json()["total"] == base_a


if __name__ == "__main__":
    test_fluxo_completo()
    test_contador_de_nao_lidas()
    test_ordenacao_por_assunto()
    test_interno_nao_cria_solicitacao()
    print("test_tickets.py: OK")
