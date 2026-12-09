import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
)
from pydantic import ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import somente_empresa, usuario_atual
from app.core.documentos import apenas_digitos
from app.models import (
    Attachment, Company, DocumentoFiscal, Message, Nfse, SolicitacaoEmissao,
    Ticket, User,
)
from app.schemas.common import PaginatedResponse
from app.schemas.ticket import (
    ContadorNaoLidas,
    LIMITE_CORPO,
    SolicitacaoDetailOut,
    SolicitacaoEmissaoCreate,
    SolicitacaoOut,
    StatusUpdate,
    TomadorSugestao,
)
from app.services.audit_service import registrar_acao
from app.services.ticket_service import (
    TIPOS_NOTA, detalhe_dict, nao_lidas, nota_entregue, resumo_dict,
    validar_transicao,
)

router = APIRouter(prefix="/tickets", tags=["tickets"])

# Campos permitidos para ordenação (whitelist evita injection via parâmetro).
ORDENACAO = {
    "public_id": Ticket.public_id,
    "assunto": Ticket.assunto,
    "tipo": Ticket.tipo,
    "empresa": Company.nome,
    "status": Ticket.status,
    "ultima_mensagem": func.coalesce(
        select(func.max(Message.created_at))
        .where(Message.ticket_id == Ticket.id)
        .scalar_subquery(),
        Ticket.created_at,
    ),
    "created_at": Ticket.created_at,
}

MAX_ANEXO = 3 * 1024 * 1024
TIPOS_ACEITOS = frozenset({
    "application/pdf",
    "application/xml",
    "text/xml",
    "image/png",
    "image/jpeg",
    "text/plain",
    "text/csv",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
})


def _ticket_por_public_id(db: Session, public_id: str) -> Ticket | None:
    try:
        uuid.UUID(public_id)
    except (ValueError, AttributeError, TypeError):
        return None
    return db.execute(
        select(Ticket).where(Ticket.public_id == public_id)
    ).scalar_one_or_none()


def _get_ticket_publico(db: Session, public_id: str, usuario: User) -> Ticket:
    ticket = _ticket_por_public_id(db, public_id)
    if not ticket:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitação não encontrada")
    return _get_ticket(db, ticket.id, usuario)


def _get_ticket(db: Session, ticket_id: int, usuario: User) -> Ticket:
    ticket = db.execute(
        select(Ticket)
        .options(
            selectinload(Ticket.messages).selectinload(Message.attachments),
            selectinload(Ticket.messages).selectinload(Message.author),
            selectinload(Ticket.company),
            selectinload(Ticket.creator),
            selectinload(Ticket.emissao),
        )
        .where(Ticket.id == ticket_id)
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitação não encontrada")
    if usuario.role == "empresa" and ticket.company_id != usuario.company_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solicitação de outra empresa")
    return ticket


@router.get("/", response_model=PaginatedResponse[SolicitacaoOut])
def listar_tickets(
    status_filtro: Optional[str] = None,
    tipo: Optional[str] = None,
    empresa_id: Optional[int] = None,
    periodo: Optional[str] = None,
    busca: Optional[str] = None,
    page: int = 1,
    page_size: int = 20,
    ordenar_por: str = "created_at",
    direcao: str = "desc",
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    query = select(Ticket).options(
        selectinload(Ticket.messages),
        selectinload(Ticket.company),
        selectinload(Ticket.creator),
    ).join(Company, Ticket.company_id == Company.id)
    if usuario.role == "empresa":
        query = query.where(Ticket.company_id == usuario.company_id)
    elif empresa_id is not None:
        query = query.where(Ticket.company_id == empresa_id)
    if status_filtro:
        query = query.where(Ticket.status == status_filtro)
    if tipo in ("duvida", "emissao_nfse"):
        query = query.where(Ticket.tipo == tipo)
    if busca:
        query = query.where(Ticket.assunto.icontains(busca))
    if periodo and len(periodo) == 7:
        inicio = datetime.strptime(periodo, "%Y-%m")
        fim = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
        query = query.where(Ticket.created_at >= inicio, Ticket.created_at < fim)

    total = db.execute(select(func.count()).select_from(query.subquery())).scalar() or 0
    coluna = ORDENACAO.get(ordenar_por, Ticket.created_at)
    ordem = coluna.asc() if direcao == "asc" else coluna.desc()
    tickets = db.execute(
        query.order_by(ordem, Ticket.public_id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).scalars().all()
    return PaginatedResponse[SolicitacaoOut](
        items=[SolicitacaoOut(**resumo_dict(t, usuario)) for t in tickets],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=(total + page_size - 1) // page_size if total else 0,
    )


@router.get("/emissao/tomadores", response_model=list[TomadorSugestao])
def sugerir_tomadores(
    busca: str = "",
    usuario: User = Depends(somente_empresa),
    db: Session = Depends(get_db),
):
    """Tomadores recorrentes das NFS-e já emitidas pela própria empresa.

    As notas não guardam o endereço do tomador; a sugestão preenche a
    identificação e o último serviço, e o formulário continua pedindo o
    endereço (com busca de CEP).
    """
    consulta = (
        select(Nfse)
        .join(DocumentoFiscal, Nfse.documento_fiscal_id == DocumentoFiscal.id)
        .where(
            DocumentoFiscal.empresa_id == usuario.company_id,
            func.lower(Nfse.role) == "prestado",
            or_(Nfse.cnpj_tomador.isnot(None), Nfse.cpf_tomador.isnot(None)),
        )
    )

    termo = busca.strip()
    if termo:
        digitos = apenas_digitos(termo)
        if digitos:
            consulta = consulta.where(
                or_(
                    Nfse.cnpj_tomador.contains(digitos),
                    Nfse.cpf_tomador.contains(digitos),
                )
            )
        else:
            consulta = consulta.where(Nfse.razao_social_tomador.ilike(f"%{termo}%"))

    notas = db.execute(
        consulta.order_by(Nfse.data_emissao.desc().nullslast(), Nfse.id.desc()).limit(300)
    ).scalars().all()

    vistos: dict[str, TomadorSugestao] = {}
    for nota in notas:
        documento = apenas_digitos(nota.cnpj_tomador or nota.cpf_tomador)
        if not documento:
            continue
        if documento in vistos:
            vistos[documento].total_notas += 1
            continue
        vistos[documento] = TomadorSugestao(
            tomador_tipo="PJ" if len(documento) == 14 else "PF",
            tomador_documento=documento,
            tomador_nome=nota.razao_social_tomador or documento,
            tomador_im=nota.inscricao_municipal_tomador,
            total_notas=1,
            ultima_emissao=nota.data_emissao,
            ultima_descricao_servico=nota.descricao_servico,
            ultimo_codigo_servico=nota.codigo_servico,
            aliquota_iss=float(nota.aliquota_iss) if nota.aliquota_iss is not None else None,
            iss_retido=(nota.iss_retido == "2") if nota.iss_retido is not None else None,
        )

    # Ordena por frequência preservando a ordem de recência dentro do mesmo total.
    return sorted(vistos.values(), key=lambda item: item.total_notas, reverse=True)[:20]


def _tipo_confere(tipo: str, conteudo: bytes) -> bool:
    """Confere assinatura mínima do arquivo, sem depender só do content-type do cliente."""
    if tipo == "application/pdf":
        return conteudo.startswith(b"%PDF")
    if tipo in ("application/xml", "text/xml"):
        inicio = conteudo.lstrip()[:64].lower()
        return inicio.startswith(b"<?xml") or inicio.startswith(b"<")
    if tipo == "image/png":
        return conteudo.startswith(b"\x89PNG\r\n\x1a\n")
    if tipo == "image/jpeg":
        return conteudo.startswith(b"\xff\xd8\xff")
    if tipo in ("text/plain", "text/csv"):
        return b"\x00" not in conteudo[:1024]
    if tipo in (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ):
        return conteudo.startswith(b"PK\x03\x04")
    return False


async def _validar_anexos(files: list[UploadFile]) -> list[tuple[str, str, bytes]]:
    """Valida tipo/tamanho e lê o conteúdo dos anexos (mesmas regras para criar e responder)."""
    validados = []
    for arquivo in files:
        tipo = arquivo.content_type or "application/octet-stream"
        if tipo not in TIPOS_ACEITOS:
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, f"Tipo não aceito: {tipo}"
            )
        # Checa o tamanho antes de carregar o arquivo inteiro na memória.
        if arquivo.size is not None and arquivo.size > MAX_ANEXO:
            raise HTTPException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                "Anexo excede o limite de 3 MB",
            )
        conteudo = await arquivo.read()
        if not _tipo_confere(tipo, conteudo):
            raise HTTPException(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                "O conteúdo do arquivo não corresponde ao tipo declarado",
            )
        if len(conteudo) > MAX_ANEXO:
            raise HTTPException(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                "Anexo excede o limite de 3 MB",
            )
        validados.append((arquivo.filename or "arquivo", tipo, conteudo))
    return validados


@router.post("/", response_model=SolicitacaoDetailOut, status_code=status.HTTP_201_CREATED)
async def criar_ticket(
    assunto: str = Form(...),
    corpo: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    usuario: User = Depends(somente_empresa),
    db: Session = Depends(get_db),
):
    if len(assunto.strip()) < 3 or len(assunto.strip()) > 255:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "O assunto deve ter entre 3 e 255 caracteres",
        )
    if not corpo.strip() or len(corpo) > LIMITE_CORPO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"A mensagem deve ter entre 1 e {LIMITE_CORPO} caracteres",
        )

    ticket = Ticket(
        company_id=usuario.company_id,
        assunto=assunto.strip(),
        status="aberta",
        created_by_id=usuario.id,
    )
    db.add(ticket)
    db.flush()
    mensagem = Message(ticket_id=ticket.id, author_id=usuario.id, corpo=corpo)
    db.add(mensagem)
    db.flush()

    anexos = await _validar_anexos(files)
    for nome, tipo, conteudo in anexos:
        db.add(Attachment(
            message_id=mensagem.id,
            nome_original=os.path.basename(nome)[:255],
            content_type=tipo,
            tamanho=len(conteudo),
            conteudo=conteudo,
        ))

    registrar_acao(
        db, "solicitacao_criada", "solicitacao", entidade_id=ticket.id,
        detalhes={"tipo": "duvida", "anexos": len(anexos)},
        usuario=usuario, commit=False,
    )
    db.commit()
    return SolicitacaoDetailOut(**detalhe_dict(_get_ticket(db, ticket.id, usuario), usuario))


@router.post(
    "/emissao", response_model=SolicitacaoDetailOut, status_code=status.HTTP_201_CREATED
)
async def criar_solicitacao_emissao(
    dados: str = Form(...),
    files: list[UploadFile] = File(default=[]),
    usuario: User = Depends(somente_empresa),
    db: Session = Depends(get_db),
):
    try:
        payload = SolicitacaoEmissaoCreate.model_validate_json(dados)
    except ValidationError as erro:
        mensagem = erro.errors()[0].get("msg", "Dados da emissão inválidos")
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            mensagem.removeprefix("Value error, "),
        )

    assunto = f"Emissão de NFS-e — {payload.tomador_nome}"[:255]
    ticket = Ticket(
        company_id=usuario.company_id,
        assunto=assunto,
        tipo="emissao_nfse",
        status="aberta",
        created_by_id=usuario.id,
    )
    db.add(ticket)
    db.flush()

    db.add(SolicitacaoEmissao(
        ticket_id=ticket.id,
        tomador_tipo=payload.tomador_tipo,
        tomador_documento=payload.tomador_documento,
        tomador_nome=payload.tomador_nome,
        tomador_im=payload.tomador_im,
        tomador_email=payload.tomador_email,
        tomador_telefone=payload.tomador_telefone,
        cep=payload.cep,
        logradouro=payload.logradouro,
        numero=payload.numero,
        complemento=payload.complemento,
        bairro=payload.bairro,
        municipio=payload.municipio,
        uf=payload.uf,
        descricao_servico=payload.descricao_servico,
        valor_servico=payload.valor_servico,
        competencia=payload.competencia,
        municipio_prestacao=payload.municipio_prestacao,
        uf_prestacao=payload.uf_prestacao,
        iss_retido=payload.iss_retido,
        observacoes=payload.observacoes,
    ))

    # A conversa começa com o resumo do pedido; os dados completos ficam
    # estruturados em solicitacao_emissao e aparecem no detalhe.
    linhas = [
        f"Solicitação de emissão de NFS-e para {payload.tomador_nome} "
        f"({payload.tomador_documento}).",
        "",
        payload.descricao_servico,
    ]
    if payload.observacoes:
        linhas += ["", f"Observações: {payload.observacoes}"]
    mensagem = Message(ticket_id=ticket.id, author_id=usuario.id, corpo="\n".join(linhas))
    db.add(mensagem)
    db.flush()

    anexos = await _validar_anexos(files)
    for nome, tipo, conteudo in anexos:
        db.add(Attachment(
            message_id=mensagem.id,
            nome_original=os.path.basename(nome)[:255],
            content_type=tipo,
            tamanho=len(conteudo),
            conteudo=conteudo,
        ))

    registrar_acao(
        db, "solicitacao_criada", "solicitacao", entidade_id=ticket.id,
        detalhes={
            "tipo": "emissao_nfse",
            "tomador_documento": payload.tomador_documento,
            "anexos": len(anexos),
        },
        usuario=usuario, commit=False,
    )
    db.commit()
    return SolicitacaoDetailOut(**detalhe_dict(_get_ticket(db, ticket.id, usuario), usuario))


@router.get("/nao-lidas/count", response_model=ContadorNaoLidas)
def contar_nao_lidas(
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    """Conta solicitações com mensagem da parte contrária ainda não lida.

    Usa a mesma regra do selo da lista (`nao_lidas`) e a mesma ACL da listagem:
    empresa vê só as próprias; equipe interna vê todas as solicitações.
    """
    query = select(Ticket).options(
        selectinload(Ticket.messages).selectinload(Message.author)
    )
    if usuario.role == "empresa":
        query = query.where(Ticket.company_id == usuario.company_id)
    tickets = db.execute(query).scalars().unique().all()
    return ContadorNaoLidas(total=sum(1 for t in tickets if nao_lidas(t, usuario)))


@router.get("/{public_id}", response_model=SolicitacaoDetailOut)
def ver_ticket(
    public_id: str,
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket_publico(db, public_id, usuario)
    if usuario.role == "empresa":
        ticket.viewed_at_company = datetime.now(timezone.utc)
    else:
        ticket.viewed_at_internal = datetime.now(timezone.utc)
    db.commit()
    return SolicitacaoDetailOut(**detalhe_dict(ticket, usuario))


@router.post("/{public_id}/messages", response_model=SolicitacaoDetailOut)
async def enviar_mensagem(
    public_id: str,
    corpo: str = Form(""),
    encerrar: bool = Form(False),
    entrega_nota: bool = Form(False),
    files: list[UploadFile] = File(default=[]),
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket_publico(db, public_id, usuario)
    interno = usuario.role in ("admin", "funcionario")
    anexos_validados = await _validar_anexos(files)
    tem_nota = any(tipo in TIPOS_NOTA for _, tipo, _ in anexos_validados)

    # Emissão de NFS-e: a nota (PDF/XML) é obrigatória na entrega e no
    # encerramento; mensagens de dúvida da equipe continuam livres.
    if interno and ticket.tipo == "emissao_nfse":
        if entrega_nota and not tem_nota:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Anexe a nota fiscal (PDF ou XML) para enviar a nota",
            )
        if encerrar and not (tem_nota or nota_entregue(ticket)):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Anexe a nota fiscal (PDF ou XML) antes de encerrar",
            )

    texto = corpo.strip()
    if not texto and interno and ticket.tipo == "emissao_nfse" and (entrega_nota or encerrar):
        texto = "Segue a nota fiscal."
    if not texto or len(texto) > LIMITE_CORPO:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"A mensagem deve ter entre 1 e {LIMITE_CORPO} caracteres",
        )

    if usuario.role == "empresa":
        if ticket.status == "encerrada":
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Solicitação encerrada")
        if ticket.status != "respondida":
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Aguarde a resposta da equipe para continuar a conversa",
            )

    # A equipe só responde depois de assumir; o envio pode concluir ou encerrar.
    if interno:
        if ticket.status not in ("em_atendimento", "respondida"):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY,
                "Assuma a solicitação antes de responder",
            )
        if encerrar:
            destino = "encerrada"
        elif ticket.status == "em_atendimento":
            destino = "respondida"
        else:
            destino = None
        if destino:
            validar_transicao(usuario, ticket.status, destino)
            registrar_acao(
                db, "status_alterado", "solicitacao", entidade_id=ticket.id,
                detalhes={"de": ticket.status, "para": destino},
                usuario=usuario, commit=False,
            )
            ticket.status = destino

    mensagem = Message(ticket_id=ticket.id, author_id=usuario.id, corpo=texto)
    db.add(mensagem)
    db.flush()
    for nome, tipo, conteudo in anexos_validados:
        db.add(Attachment(
            message_id=mensagem.id,
            nome_original=os.path.basename(nome)[:255],
            content_type=tipo,
            tamanho=len(conteudo),
            conteudo=conteudo,
        ))

    if usuario.role == "empresa":
        ticket.viewed_at_internal = None
    else:
        ticket.viewed_at_company = None

    registrar_acao(
        db, "mensagem_enviada", "solicitacao", entidade_id=ticket.id,
        detalhes={
            "anexos": len(anexos_validados),
            "entrega_nota": entrega_nota,
        },
        usuario=usuario, commit=False,
    )
    db.commit()
    return SolicitacaoDetailOut(**detalhe_dict(_get_ticket(db, ticket.id, usuario), usuario))


@router.patch("/{public_id}/status", response_model=SolicitacaoDetailOut)
def alterar_status(
    public_id: str,
    body: StatusUpdate,
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket_publico(db, public_id, usuario)
    validar_transicao(usuario, ticket.status, body.status)
    if (
        ticket.tipo == "emissao_nfse"
        and body.status == "encerrada"
        and not nota_entregue(ticket)
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Anexe a nota fiscal (PDF ou XML) na resposta antes de encerrar",
        )
    anterior = ticket.status
    ticket.status = body.status
    registrar_acao(
        db, "status_alterado", "solicitacao", entidade_id=ticket.id,
        detalhes={"de": anterior, "para": body.status}, usuario=usuario, commit=False,
    )
    db.commit()
    return SolicitacaoDetailOut(**detalhe_dict(ticket, usuario))


@router.get("/{public_id}/attachments/{anexo_id}/download")
def baixar_anexo(
    public_id: str,
    anexo_id: int,
    usuario: User = Depends(usuario_atual),
    db: Session = Depends(get_db),
):
    ticket = _get_ticket_publico(db, public_id, usuario)
    anexo = db.execute(
        select(Attachment)
        .join(Message, Attachment.message_id == Message.id)
        .where(Attachment.id == anexo_id, Message.ticket_id == ticket.id)
    ).scalar_one_or_none()
    if not anexo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Anexo não encontrado")
    registrar_acao(
        db, "anexo_baixado", "solicitacao", entidade_id=ticket.id,
        detalhes={"anexo_id": anexo.id}, usuario=usuario,
    )
    nome = anexo.nome_original.replace('"', "")
    return Response(
        content=anexo.conteudo,
        media_type=anexo.content_type,
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )
