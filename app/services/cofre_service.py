"""Sincronizacao do cofre: varre o Drive, copia os PDFs e le o texto.

Roda em background com sessao propria (o mesmo padrao dos downloads de NFSe).
Cada arquivo e processado isoladamente: um PDF estranho nao derruba o lote.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import decrypt_bytes
from app.models import (
    Company,
    CofreArquivo,
    CofreArquivoConteudo,
    CofreJob,
    DocumentoFiscal,
    DriveConnection,
    PgdasD,
)
from app.models.documento_fiscal import TipoDocumento
from app.services import cofre_pdf
from app.services.drive_service import (
    PASTA_MIME,
    PDF_MIME,
    DriveConfigError,
    _servico,
)

logger = logging.getLogger(__name__)

LIMITE_PASTAS = 2_000
LIMITE_ARQUIVOS = 20_000
TAMANHO_MAXIMO = 25 * 1024 * 1024  # 25 MB por PDF
COMMIT_A_CADA = 10

CAMPOS_DRIVE = "id,name,mimeType,size,modifiedTime,md5Checksum"


def _agora() -> datetime:
    return datetime.now(timezone.utc)


def _json(valor) -> str:
    return json.dumps(valor, ensure_ascii=False, default=str)


def _conexao(db: Session) -> DriveConnection:
    conexao = (
        db.query(DriveConnection)
        .filter(DriveConnection.ativo.is_(True))
        .order_by(DriveConnection.id.desc())
        .first()
    )
    if not conexao:
        raise DriveConfigError("Nenhuma conexao com o Google Drive configurada.")
    return conexao


def _servico_da_conexao(conexao: DriveConnection):
    credenciais = json.loads(decrypt_bytes(conexao.credentials_encrypted))
    return _servico(credenciais)


def _data_drive(valor: str | None) -> datetime | None:
    if not valor:
        return None
    try:
        return datetime.fromisoformat(valor.replace("Z", "+00:00"))
    except ValueError:
        return None


def sincronizar(job_id: str) -> None:
    """Ponto de entrada do background task. Nunca levanta excecao."""
    db = SessionLocal()
    try:
        job = db.get(CofreJob, job_id)
        if not job:
            logger.warning("Job do cofre %s nao encontrado", job_id)
            return

        job.status = "running"
        job.iniciado_em = _agora()
        db.commit()

        try:
            conexao = _conexao(db)
            servico = _servico_da_conexao(conexao)
            _varrer(db, job, conexao, servico)
            job.status = "done"
            job.mensagem = "Sincronizacao concluida."
        except DriveConfigError as exc:
            job.status = "error"
            job.mensagem = str(exc)
        except Exception as exc:  # noqa: BLE001 - o job precisa terminar com estado
            logger.exception("Falha na sincronizacao do cofre")
            job.status = "error"
            job.mensagem = f"Falha inesperada: {exc}"
        finally:
            job.finalizado_em = _agora()
            db.commit()
    finally:
        db.close()


def _varrer(db: Session, job: CofreJob, conexao: DriveConnection, servico) -> None:
    """Duas fases: mapeia pastas/PDFs e depois le os arquivos.

    Separar as fases deixa a barra de progresso honesta: no mapeamento o total
    ainda cresce; na leitura o percentual é estável.
    """
    job.fase = "mapeando"
    job.status = "running"
    db.commit()

    fila: list[tuple[str, str]] = [(conexao.root_folder_id, "")]
    pdfs: list[tuple[dict, str, str]] = []
    visitadas = 0
    limite_atingido = False

    while fila and not limite_atingido:
        pasta_id, caminho = fila.pop(0)
        visitadas += 1
        if visitadas > LIMITE_PASTAS:
            job.mensagem = "Limite de pastas atingido; sincronizacao parcial."
            break

        token = None
        while True:
            resposta = (
                servico.files()
                .list(
                    q=f"'{pasta_id}' in parents and trashed = false",
                    fields=f"nextPageToken, files({CAMPOS_DRIVE})",
                    pageSize=1000,
                    pageToken=token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )

            for item in resposta.get("files", []):
                mime = item.get("mimeType", "")
                if mime == PASTA_MIME:
                    novo_caminho = f"{caminho}/{item.get('name', 'sem nome')}".strip("/")
                    fila.append((item["id"], novo_caminho))
                    job.total_pastas += 1
                    continue

                job.total_arquivos += 1
                if job.total_arquivos > LIMITE_ARQUIVOS:
                    limite_atingido = True
                    job.mensagem = "Limite de arquivos atingido; sincronizacao parcial."
                    break

                if mime == PDF_MIME:
                    pdfs.append((item, pasta_id, caminho))

            token = resposta.get("nextPageToken")
            if not token or limite_atingido:
                break

        db.commit()

    job.total_pdfs = len(pdfs)
    job.fase = "lendo"
    job.avaliados = 0
    db.commit()

    for indice, (item, pasta_id, caminho) in enumerate(pdfs, start=1):
        try:
            _processar(db, job, conexao, servico, item, pasta_id, caminho)
        except Exception:  # noqa: BLE001 - segue para o proximo arquivo
            logger.exception("Falha ao processar %s", item.get("name", "sem nome"))
            db.rollback()
            job.erros += 1

        job.avaliados = indice
        if indice % COMMIT_A_CADA == 0:
            db.commit()

    job.fase = None
    db.commit()


def _processar(
    db: Session,
    job: CofreJob,
    conexao: DriveConnection,
    servico,
    item: dict,
    pasta_id: str,
    caminho: str,
) -> None:
    """Indexa um PDF. Falhas de um arquivo nao interrompem o lote."""
    drive_id = item["id"]
    md5 = item.get("md5Checksum")
    nome = item.get("name", "sem nome")
    tamanho = int(item.get("size") or 0)

    arquivo = (
        db.query(CofreArquivo)
        .filter(CofreArquivo.drive_file_id == drive_id)
        .one_or_none()
    )

    if arquivo and md5 and arquivo.md5 == md5 and arquivo.status not in (
        cofre_pdf.PENDENTE,
        cofre_pdf.ERRO,
    ):
        # Mesmo conteudo e ja processado: nada a fazer.
        return

    if arquivo is None:
        arquivo = CofreArquivo(drive_file_id=drive_id)
        db.add(arquivo)

    arquivo.drive_connection_id = conexao.id
    arquivo.pasta_id = pasta_id
    arquivo.pasta_caminho = caminho
    arquivo.nome = nome[:500]
    arquivo.mime = item.get("mimeType")
    arquivo.tamanho = tamanho
    arquivo.md5 = md5
    arquivo.modified_time = _data_drive(item.get("modifiedTime"))
    arquivo.status = cofre_pdf.PENDENTE
    arquivo.erro = None
    arquivo.texto = None
    arquivo.texto_chars = None
    arquivo.extraido = None
    arquivo.pendencias = None
    arquivo.documento_fiscal_id = None
    db.flush()

    if tamanho > TAMANHO_MAXIMO:
        arquivo.status = cofre_pdf.IGNORADO
        arquivo.erro = f"PDF com {tamanho // (1024 * 1024)} MB; limite de 25 MB."
        job.ignorados += 1
        job.processados += 1
        return

    dados = (
        servico.files()
        .get_media(fileId=drive_id, supportsAllDrives=True)
        .execute()
    )

    arquivo.conteudo_hash = hashlib.sha256(dados).hexdigest()
    arquivo.conteudo_bytes = len(dados)

    if arquivo.conteudo is None:
        arquivo.conteudo = CofreArquivoConteudo(conteudo=dados)
    else:
        arquivo.conteudo.conteudo = dados

    try:
        texto = cofre_pdf.extrair_texto(dados)
    except cofre_pdf.PdfProtegido as exc:
        arquivo.status = cofre_pdf.PROTEGIDO
        arquivo.erro = str(exc)
        job.processados += 1
        job.ignorados += 1
        return
    except cofre_pdf.PdfInvalido as exc:
        arquivo.status = cofre_pdf.ERRO
        arquivo.erro = str(exc)
        job.processados += 1
        job.erros += 1
        return

    arquivo.texto = texto
    arquivo.texto_chars = len(texto)

    if len(texto) < 40:
        arquivo.status = cofre_pdf.SEM_TEXTO
        arquivo.erro = "PDF sem camada de texto (provavel digitalizacao)."
        job.processados += 1
        job.ignorados += 1
        return

    tipo = cofre_pdf.classificar(texto)
    arquivo.tipo_documento = tipo

    if tipo is None:
        arquivo.status = cofre_pdf.LAYOUT_DESCONHECIDO
        arquivo.erro = "Documento nao identificado como Simples Nacional."
        job.processados += 1
        job.ignorados += 1
        return

    if tipo == "das":
        # Ainda sem amostra real de DAS para validar o parser.
        arquivo.status = cofre_pdf.LAYOUT_DESCONHECIDO
        arquivo.erro = "DAS identificado, mas o layout ainda nao foi validado."
        job.processados += 1
        job.ignorados += 1
        return

    dados_pgdas = cofre_pdf.parse_pgdas_d(texto)
    arquivo.cnpj = dados_pgdas.get("cnpj")
    arquivo.periodo = dados_pgdas.get("periodo")
    arquivo.extraido = _json(dados_pgdas)
    arquivo.pendencias = _json(dados_pgdas.get("pendencias") or [])

    if not arquivo.cnpj or not arquivo.periodo:
        arquivo.status = cofre_pdf.LAYOUT_DESCONHECIDO
        arquivo.erro = "Nao foi possivel ler CNPJ ou periodo de apuracao."
        job.processados += 1
        job.ignorados += 1
        return

    empresa = db.query(Company).filter(Company.cnpj == arquivo.cnpj).one_or_none()
    if empresa is None:
        arquivo.status = cofre_pdf.EMPRESA_NAO_CADASTRADA
        arquivo.erro = f"CNPJ {arquivo.cnpj} nao cadastrado no sistema."
        job.processados += 1
        job.ignorados += 1
        return

    arquivo.empresa_id = empresa.id
    documento = _salvar_documento(db, empresa, arquivo, dados_pgdas)
    arquivo.documento_fiscal_id = documento.id
    arquivo.status = cofre_pdf.CLASSIFICADO
    job.processados += 1
    job.classificados += 1
    return


def _salvar_documento(
    db: Session, empresa: Company, arquivo: CofreArquivo, dados: dict
) -> DocumentoFiscal:
    numero = dados.get("numero_declaracao")
    consulta = db.query(DocumentoFiscal).filter(
        DocumentoFiscal.empresa_id == empresa.id,
        DocumentoFiscal.tipo_documento == TipoDocumento.PGDAS_D,
        DocumentoFiscal.periodo == dados["periodo"],
    )
    if numero:
        consulta = consulta.filter(DocumentoFiscal.numero_documento == numero)
    documento = consulta.order_by(DocumentoFiscal.id.desc()).first()

    if documento is None:
        documento = DocumentoFiscal(
            empresa_id=empresa.id,
            tipo_documento=TipoDocumento.PGDAS_D,
            periodo=dados["periodo"],
            numero_documento=numero,
            situacao="transmitida",
        )
        db.add(documento)

    documento.data_emissao = dados.get("data_transmissao")
    documento.valor_total = dados.get("valor_total_das")
    documento.arquivo_fonte = f"drive:{arquivo.drive_file_id}"
    documento.ativo = True
    db.flush()

    pgdas = (
        db.query(PgdasD)
        .filter(PgdasD.documento_fiscal_id == documento.id)
        .one_or_none()
    )
    if pgdas is None:
        pgdas = PgdasD(documento_fiscal_id=documento.id, cnpj=arquivo.cnpj, periodo_apuracao=dados["periodo"])
        db.add(pgdas)

    pgdas.cnpj = arquivo.cnpj
    pgdas.razao_social = dados.get("razao_social")
    pgdas.periodo_apuracao = dados["periodo"]
    pgdas.regime_apuracao = dados.get("regime")
    pgdas.receita_bruta_total = dados.get("receita_total")
    pgdas.receita_competencia = (
        dados.get("receita_total") if dados.get("regime") == "Competência" else None
    )
    pgdas.receita_caixa = (
        dados.get("receita_total") if dados.get("regime") == "Caixa" else None
    )
    pgdas.receita_mercado_interno = dados.get("receita_interna")
    pgdas.receita_mercado_externo = dados.get("receita_externa")
    pgdas.rbt12 = dados.get("rbt12")
    pgdas.rbt12_interno = dados.get("rbt12_interno")
    pgdas.rbt12_externo = dados.get("rbt12_externo")
    pgdas.valor_irpj = dados.get("valor_irpj")
    pgdas.valor_csll = dados.get("valor_csll")
    pgdas.valor_pis = dados.get("valor_pis")
    pgdas.valor_cofins = dados.get("valor_cofins")
    pgdas.valor_ipi = dados.get("valor_ipi")
    pgdas.valor_icms = dados.get("valor_icms")
    pgdas.valor_iss = dados.get("valor_iss")
    pgdas.valor_cpp = dados.get("valor_cpp")
    pgdas.valor_total_das = dados.get("valor_total_das")
    pgdas.anexo = dados.get("anexo")
    pgdas.data_transmissao = dados.get("data_transmissao")
    pgdas.recibo_transmissao = dados.get("recibo_transmissao")
    db.flush()

    return documento
