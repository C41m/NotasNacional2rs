"""Cliente de leitura do Google Drive para a conexao do cofre.

Nada aqui grava, move ou apaga arquivos: o escopo e sempre `drive.readonly`.
"""
import json
import logging
import re
from typing import Any

import httplib2
from google.auth.exceptions import RefreshError, TransportError
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]
PASTA_MIME = "application/vnd.google-apps.folder"
PDF_MIME = "application/pdf"
LIMITE_TESTE = 1000
TIMEOUT_SEGUNDOS = 20

_CHAVES_OBRIGATORIAS = ("type", "client_email", "private_key", "token_uri")


class DriveConfigError(ValueError):
    """Erro de configuracao que pode ser mostrado ao usuario sem vazar segredo."""


def parse_folder_id(valor: str) -> str:
    """Aceita link do Drive, link com `id=` ou o ID puro da pasta."""
    valor = (valor or "").strip()
    if not valor:
        raise DriveConfigError("Informe o link ou o ID da pasta do Google Drive.")

    match = re.search(r"/folders/([A-Za-z0-9_-]+)", valor)
    if match:
        return match.group(1)

    match = re.search(r"[?&]id=([A-Za-z0-9_-]+)", valor)
    if match:
        return match.group(1)

    if re.fullmatch(r"[A-Za-z0-9_-]{10,}", valor):
        return valor

    raise DriveConfigError(
        "Link de pasta invalido. Use algo como "
        "https://drive.google.com/drive/folders/ABC123..."
    )


def validar_credenciais(credentials: dict[str, Any] | None) -> dict[str, Any]:
    """Valida o JSON da conta de servico e devolve uma copia normalizada."""
    if not isinstance(credentials, dict) or not credentials:
        raise DriveConfigError("Envie o JSON da conta de servico do Google Cloud.")

    if len(json.dumps(credentials)) > 50_000:
        raise DriveConfigError("O JSON da conta de servico e grande demais.")

    if credentials.get("type") != "service_account":
        raise DriveConfigError(
            "Este JSON nao e de uma conta de servico. No Google Cloud, gere a "
            "chave em IAM > Contas de servico > Chaves."
        )

    faltando = [chave for chave in _CHAVES_OBRIGATORIAS if not credentials.get(chave)]
    if faltando:
        raise DriveConfigError(
            "O JSON da conta de servico esta incompleto (faltam: "
            + ", ".join(faltando)
            + ")."
        )

    email = str(credentials["client_email"]).strip()
    if "@" not in email:
        raise DriveConfigError("O e-mail da conta de servico no JSON e invalido.")

    if not str(credentials["private_key"]).startswith("-----BEGIN PRIVATE KEY-----"):
        raise DriveConfigError("A chave privada do JSON esta em formato inesperado.")

    return credentials


_ERROS_DE_REDE = (TransportError, httplib2.ServerNotFoundError, ConnectionError, TimeoutError)


def _servico(credentials: dict[str, Any]):
    try:
        creds = service_account.Credentials.from_service_account_info(
            credentials, scopes=SCOPES
        )
        creds.refresh(Request())
    except _ERROS_DE_REDE as exc:
        logger.warning("Sem acesso ao Google ao montar credencial: %s", exc)
        raise DriveConfigError(
            "Não foi possível alcançar o Google. Verifique a internet do servidor e "
            "tente de novo."
        ) from exc
    except (RefreshError, ValueError) as exc:  # credencial malformada ou recusada
        logger.warning("Credencial do Drive recusada: %s", exc)
        raise DriveConfigError(
            "A chave da conta de servico nao foi aceita pelo Google. "
            "Gere uma chave nova e tente de novo."
        ) from exc
    except Exception as exc:
        logger.warning("Falha inesperada ao montar credencial do Drive: %s", exc)
        raise DriveConfigError(
            "A chave da conta de servico nao foi aceita pelo Google. "
            "Gere uma chave nova e tente de novo."
        ) from exc

    try:
        http = AuthorizedHttp(creds, http=httplib2.Http(timeout=TIMEOUT_SEGUNDOS))
        return build("drive", "v3", http=http, cache_discovery=False)
    except _ERROS_DE_REDE as exc:
        logger.warning("Sem acesso ao Google ao carregar a API: %s", exc)
        raise DriveConfigError(
            "Não foi possível falar com o Google Drive. Verifique a internet do servidor."
        ) from exc
    except Exception as exc:
        logger.warning("Falha ao carregar a API do Drive: %s", exc)
        raise DriveConfigError(
            "Nao foi possivel carregar a API do Google Drive. Tente de novo."
        ) from exc


def _mensagem_http(exc: HttpError, email: str) -> str:
    status = getattr(exc.resp, "status", None)
    if status == 404:
        return (
            "Pasta nao encontrada. Confira o link e se ela foi compartilhada "
            f"com {email}."
        )
    if status == 403:
        return (
            "Sem acesso a pasta. Compartilhe com "
            f"{email} como Leitor e confirme que a Google Drive API esta ativa "
            "no projeto do Google Cloud."
        )
    if status == 401:
        return "A credencial foi recusada pelo Google. Gere uma chave nova."
    if status == 400:
        return "O Google recusou a requisicao. Confira a chave e o ID da pasta."
    return f"Nao foi possivel falar com o Google Drive (HTTP {status or '?'})."


def testar_conexao(
    credentials: dict[str, Any], root_folder_id: str
) -> dict[str, Any]:
    """Le a pasta raiz e os filhos imediatos. Nao altera nada no Drive."""
    credentials = validar_credenciais(credentials)
    folder_id = parse_folder_id(root_folder_id)
    email = str(credentials["client_email"]).strip()
    servico = _servico(credentials)

    try:
        pasta = (
            servico.files()
            .get(
                fileId=folder_id,
                fields="id,name,mimeType",
                supportsAllDrives=True,
            )
            .execute()
        )
    except HttpError as exc:
        raise DriveConfigError(_mensagem_http(exc, email)) from exc

    if pasta.get("mimeType") != PASTA_MIME:
        raise DriveConfigError(
            "O link aponta para um arquivo, nao para uma pasta. "
            "Abra a pasta no Drive e copie o link dela."
        )

    pastas = pdfs = outros = 0
    exemplos: list[str] = []
    page_token = None

    try:
        while True:
            resposta = (
                servico.files()
                .list(
                    q=f"'{folder_id}' in parents and trashed = false",
                    fields="nextPageToken, files(id,name,mimeType)",
                    pageSize=1000,
                    pageToken=page_token,
                    supportsAllDrives=True,
                    includeItemsFromAllDrives=True,
                )
                .execute()
            )
            for item in resposta.get("files", []):
                mime = item.get("mimeType", "")
                if mime == PASTA_MIME:
                    pastas += 1
                elif mime == PDF_MIME:
                    pdfs += 1
                    if len(exemplos) < 5:
                        exemplos.append(item.get("name", "sem nome"))
                else:
                    outros += 1

            page_token = resposta.get("nextPageToken")
            if not page_token or pastas + pdfs + outros >= LIMITE_TESTE:
                break
    except HttpError as exc:
        raise DriveConfigError(_mensagem_http(exc, email)) from exc

    logger.info(
        "Drive testado: pasta=%s pastas=%s pdfs=%s", pasta.get("name"), pastas, pdfs
    )
    return {
        "ok": True,
        "conta": email,
        "pasta": {"id": pasta.get("id", folder_id), "nome": pasta.get("name", "")},
        "resumo": {"pastas": pastas, "pdfs": pdfs, "outros": outros},
        "exemplos": exemplos,
    }
