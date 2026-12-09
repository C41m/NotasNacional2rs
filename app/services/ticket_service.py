"""Regras de negócio das solicitações — sem acesso HTTP ou SQL direto."""
from fastapi import HTTPException, status

from app.models import User
from app.schemas.ticket import EmissaoOut

# Anexos que contam como entrega da nota fiscal (DANFSe em PDF ou XML da NFS-e).
TIPOS_NOTA = frozenset({"application/pdf", "application/xml", "text/xml"})

# Fonte única da máquina de estados: (de, para) -> papéis autorizados.
# O front recebe as ações permitidas no detalhe da solicitação e não replica regras.
TRANSICOES: dict[tuple[str, str], frozenset[str]] = {
    ("aberta", "em_atendimento"): frozenset({"admin", "funcionario"}),
    ("em_atendimento", "respondida"): frozenset({"admin", "funcionario"}),
    ("em_atendimento", "encerrada"): frozenset({"admin", "funcionario"}),
    ("respondida", "encerrada"): frozenset({"admin", "funcionario"}),
    # Encerrada é terminal: a empresa não reabre; um novo assunto = nova solicitação.
}


def acoes_permitidas(usuario: User, status_atual: str) -> list[str]:
    return [
        para
        for (de, para), papéis in TRANSICOES.items()
        if de == status_atual and usuario.role in papéis
    ]


def validar_transicao(usuario: User, status_atual: str, novo_status: str) -> None:
    papéis = TRANSICOES.get((status_atual, novo_status))
    if papéis is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Transição inválida: {status_atual} → {novo_status}",
        )
    if usuario.role not in papéis:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Perfil não autorizado para esta transição",
        )


def _ultima_mensagem(ticket) -> object | None:
    return max((m for m in ticket.messages), key=lambda m: m.created_at, default=None)


def _sem_fuso(valor):
    """Normaliza datas de drivers diferentes (Postgres aware / SQLite naive)."""
    return valor.replace(tzinfo=None) if valor is not None and valor.tzinfo else valor


def nao_lidas(ticket, usuario: User) -> bool:
    """Existe mensagem da parte contrária mais recente que a última visualização?"""
    if usuario.role == "empresa":
        mensagens = [m for m in ticket.messages if m.author_id != usuario.id]
        visto = ticket.viewed_at_company
    else:
        mensagens = [
            m for m in ticket.messages if m.author and m.author.role == "empresa"
        ]
        visto = ticket.viewed_at_internal
    if not mensagens:
        return False
    ultima = max(m.created_at for m in mensagens)
    if visto is None:
        return True
    return _sem_fuso(visto) < _sem_fuso(ultima)


def resumo_dict(ticket, usuario: User) -> dict:
    ultima = _ultima_mensagem(ticket)
    return {
        "public_id": ticket.public_id,
        "empresa_id": ticket.company_id,
        "empresa_nome": ticket.company.nome if ticket.company else None,
        "assunto": ticket.assunto,
        "tipo": ticket.tipo or "duvida",
        "status": ticket.status,
        "criado_por_id": ticket.created_by_id,
        "criado_por_nome": ticket.creator.nome if ticket.creator else None,
        "created_at": ticket.created_at,
        "updated_at": ticket.updated_at,
        "nao_lidas": nao_lidas(ticket, usuario),
        "ultima_mensagem_em": ultima.created_at if ultima else None,
    }


def nota_entregue(ticket) -> bool:
    """A equipe interna já anexou PDF/XML em alguma resposta?"""
    for mensagem in ticket.messages:
        autor = mensagem.author
        if not autor or autor.role not in ("admin", "funcionario"):
            continue
        if any(anexo.content_type in TIPOS_NOTA for anexo in mensagem.attachments):
            return True
    return False


def detalhe_dict(ticket, usuario: User) -> dict:
    data = resumo_dict(ticket, usuario)
    data["acoes"] = acoes_permitidas(usuario, ticket.status)
    data["emissao"] = (
        EmissaoOut.model_validate(ticket.emissao) if ticket.emissao else None
    )
    data["nota_entregue"] = nota_entregue(ticket)
    data["mensagens"] = [
        {
            "autor_id": m.author_id,
            "autor_nome": m.author.nome if m.author else None,
            "corpo": m.corpo,
            "created_at": m.created_at,
            "anexos": [a for a in m.attachments],
        }
        for m in ticket.messages
    ]
    return data
