"""Leitura deterministica dos PDFs do Simples Nacional.

Nada de LLM: a classificacao usa ancoras de texto e o parser usa rotulos fixos
do proprio documento. Quando o layout nao bate, o chamador recebe
`layout_desconhecido` e o texto fica guardado para reprocessar depois.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

import fitz  # PyMuPDF

PDF_MIME = "application/pdf"

# Status possiveis de um arquivo no cofre.
PENDENTE = "pendente"
CLASSIFICADO = "classificado"
SEM_TEXTO = "sem_texto"
PROTEGIDO = "protegido"
LAYOUT_DESCONHECIDO = "layout_desconhecido"
EMPRESA_NAO_CADASTRADA = "empresa_nao_cadastrada"
IGNORADO = "ignorado"
ERRO = "erro"

_NUMERO = re.compile(r"\d{1,3}(?:\.\d{3})*,\d{2}")
_CNPJ = re.compile(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}")
_RECIBO = re.compile(r"\d{2}\.\d{2}\.\d{5}\.\d{7}-\d")
_AUTENTICACAO = re.compile(r"\d{5}\.\d{5}\.\d{5}\.\d{5}")
_DATA_HORA = re.compile(r"(\d{2})/(\d{2})/(\d{4})\s+(\d{2}):(\d{2}):(\d{2})")
_ANEXO = re.compile(r"Anexo\s+(I{1,3}|IV|V)\b", re.IGNORECASE)


class PdfInvalido(ValueError):
    """Arquivo que nao e um PDF legivel."""


class PdfProtegido(ValueError):
    """PDF com senha: nao ha como ler sem a senha do contribuinte."""


def _norm(valor: str) -> str:
    """Minusculo, sem acento e com espacos colapsados (para comparar rotulos)."""
    decomposto = unicodedata.normalize("NFKD", valor or "")
    sem_acento = "".join(c for c in decomposto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sem_acento).strip().lower()


def extrair_texto(dados: bytes) -> str:
    """Texto do PDF, pagina a pagina. Levanta PdfProtegido/PdfInvalido."""
    try:
        documento = fitz.open(stream=dados, filetype="pdf")
    except Exception as exc:  # arquivo corrompido ou que nao e PDF
        raise PdfInvalido("O arquivo nao pode ser aberto como PDF.") from exc

    if documento.needs_pass or documento.is_encrypted:
        raise PdfProtegido("O PDF esta protegido por senha.")

    partes: list[str] = []
    try:
        for pagina in documento:
            partes.append(pagina.get_text() or "")
    finally:
        documento.close()

    return normalizar_texto("\n".join(partes))


def normalizar_texto(texto: str) -> str:
    texto = (texto or "").replace("\r", "\n").replace("\u00a0", " ")
    linhas = []
    for linha in texto.split("\n"):
        linha = re.sub(r"[ \t]+", " ", linha).strip()
        if not linha or linha == ".":
            continue
        linhas.append(linha)
    return "\n".join(linhas)


def classificar(texto: str) -> str | None:
    """Tipo de documento pelas ancoras do proprio texto (nunca pelo nome)."""
    n = _norm(texto)

    if "programa gerador do documento de arrecadacao" in n and "simples nacional" in n:
        return "pgdas_d"

    # DAS: guia de pagamento. O layout traz o valor total e o periodo.
    if (
        "documento de arrecadacao do simples nacional" in n
        and "valor total do documento" in n
    ):
        return "das"

    return None


def _linhas(texto: str) -> list[str]:
    return [linha for linha in texto.split("\n") if linha.strip()]


def _eh_cabecalho(linha: str) -> bool:
    n = _norm(linha)
    if not n:
        return True
    if n.startswith("numero da declaracao:") or n.startswith("autenticacao:"):
        return True
    if re.fullmatch(r"pagina \d+", n):
        return True
    return False


def _achar(linhas: list[str], prefixo: str, inicio: int = 0) -> int:
    alvo = _norm(prefixo)
    for i in range(inicio, len(linhas)):
        if _norm(linhas[i]).startswith(alvo):
            return i
    return -1


def _valor_apos(linhas: list[str], prefixo: str, inicio: int = 0) -> str | None:
    """Valor do rotulo: na mesma linha (depois de ':') ou na linha seguinte."""
    i = _achar(linhas, prefixo, inicio)
    if i < 0:
        return None

    linha = linhas[i]
    if ":" in linha:
        resto = linha.split(":", 1)[1].strip()
        if resto:
            return resto

    for j in range(i + 1, min(i + 6, len(linhas))):
        if not _eh_cabecalho(linhas[j]):
            return linhas[j]
    return None


def _texto_apos(linhas: list[str], prefixo: str, paradas: tuple[str, ...] = ()) -> str | None:
    """Como `_valor_apos`, mas junta continuacoes (razao social quebra linha)."""
    i = _achar(linhas, prefixo)
    if i < 0:
        return None

    partes: list[str] = []
    linha = linhas[i]
    if ":" in linha:
        resto = linha.split(":", 1)[1].strip()
        if resto:
            partes.append(resto)

    for j in range(i + 1, len(linhas)):
        alvo = _norm(linhas[j])
        if _eh_cabecalho(linhas[j]):
            break
        if any(alvo.startswith(parada) for parada in paradas):
            break
        partes.append(linhas[j])
        if len(partes) >= 4:
            break

    texto = " ".join(partes).strip()
    return texto or None


def _numeros_apos(linhas: list[str], prefixo: str, quantidade: int, inicio: int = 0) -> list[float]:
    """Le `quantidade` numeros que vem depois do rotulo, ignorando cabecalhos."""
    i = _achar(linhas, prefixo, inicio)
    if i < 0:
        return []

    valores: list[float] = []
    for linha in linhas[i + 1:]:
        if _eh_cabecalho(linha):
            continue
        achado = _NUMERO.search(linha)
        if not achado:
            continue
        # Linha precisa ser essencialmente o numero (evita pegar datas/rotulos).
        if _norm(linha) != _norm(achado.group(0)):
            continue
        valores.append(_para_float(achado.group(0)))
        if len(valores) == quantidade:
            break
    return valores


def _para_float(valor: str) -> float:
    return float(valor.replace(".", "").replace(",", "."))


def _competencia(texto_periodo: str | None) -> str | None:
    """`01/02/2025 a 28/02/2025` -> `2025-02`."""
    if not texto_periodo:
        return None
    achado = re.search(r"(\d{2})/(\d{2})/(\d{4})", texto_periodo)
    if not achado:
        return None
    _, mes, ano = achado.groups()
    return f"{ano}-{mes}"


def _data_hora(valor: str | None) -> datetime | None:
    if not valor:
        return None
    achado = _DATA_HORA.search(valor)
    if not achado:
        return None
    dia, mes, ano, hora, minuto, segundo = (int(p) for p in achado.groups())
    return datetime(ano, mes, dia, hora, minuto, segundo)


def _cnpj(valor: str | None) -> str | None:
    if not valor:
        return None
    achado = _CNPJ.search(valor)
    return re.sub(r"\D", "", achado.group(0)) if achado else None


def _inferir_anexo(tributos: list[float]) -> str | None:
    """Deduz o anexo pela composicao dos tributos quando o PDF nao diz.

    - ISS sem CPP -> Anexo IV (servicos com ISS retido/na fonte).
    - ICMS sem ISS -> Anexo I (comercio); com IPI -> Anexo II (industria).
    - ISS com CPP -> pode ser III ou V: ambiguo, nao inventa.
    """
    if len(tributos) != 9:
        return None
    irpj, csll, cofins, pis, cpp, icms, ipi, iss, _total = tributos
    if iss > 0 and cpp == 0:
        return "IV"
    if icms > 0 and iss == 0:
        return "II" if ipi > 0 else "I"
    if ipi > 0 and icms == 0 and iss == 0:
        return "II"
    return None


def parse_pgdas_d(texto: str) -> dict:
    """Campos da Declaracao PGDAS-D. Devolve o que conseguiu ler + pendencias."""
    linhas = _linhas(texto)
    pendencias: list[str] = []

    cnpj = _cnpj(_valor_apos(linhas, "CNPJ Matriz"))
    if not cnpj:
        pendencias.append("CNPJ nao encontrado")

    razao_social = _texto_apos(
        linhas,
        "Nome empresarial",
        paradas=(
            "data de abertura",
            "optante pelo",
            "regime de apuracao",
            "no da declaracao",
            "cnpj das filiais",
        ),
    )

    periodo_txt = _valor_apos(linhas, "Periodo de Apuracao") or _valor_apos(
        linhas, "Período de Apuração"
    )
    periodo = _competencia(periodo_txt)
    if not periodo:
        pendencias.append("Periodo de apuracao nao encontrado")

    regime = _valor_apos(linhas, "Regime de Apuracao")
    numero_declaracao = _valor_apos(linhas, "No da Declaracao")

    rpa = _numeros_apos(linhas, "Receita Bruta do PA (RPA)", 3)
    rbt12 = _numeros_apos(linhas, "ao PA (RBT12)", 3)

    tributos = _numeros_apos(
        linhas, "Total do Debito Declarado (exigivel + suspenso) (R$)", 9,
        inicio=max(_achar(linhas, "2.8) Total Geral da Empresa"), 0),
    )
    if len(tributos) != 9:
        pendencias.append("Tributos do total geral nao encontrados")

    receita_auferida = _numeros_apos(linhas, "2.6) Resumo da Declaracao", 2)

    transmissao = _data_hora(
        _valor_apos(linhas, "Data e horario da transmissao da Declaracao")
    )

    recibo = autenticacao = None
    for linha in reversed(linhas):
        if not recibo:
            achado = _RECIBO.search(linha)
            if achado:
                recibo = achado.group(0)
        if not autenticacao:
            achado = _AUTENTICACAO.search(linha)
            if achado:
                autenticacao = achado.group(0)
        if recibo and autenticacao:
            break

    anexo = None
    anexo_origem = None
    achado_anexo = _ANEXO.search(texto)
    if achado_anexo:
        anexo = achado_anexo.group(1).upper()
        anexo_origem = "texto"
    else:
        anexo = _inferir_anexo(tributos)
        anexo_origem = "tributos" if anexo else None

    dados = {
        "cnpj": cnpj,
        "razao_social": razao_social,
        "periodo": periodo,
        "regime": regime,
        "numero_declaracao": numero_declaracao,
        "receita_interna": rpa[0] if len(rpa) == 3 else None,
        "receita_externa": rpa[1] if len(rpa) == 3 else None,
        "receita_total": rpa[2] if len(rpa) == 3 else None,
        "rbt12_interno": rbt12[0] if len(rbt12) == 3 else None,
        "rbt12_externo": rbt12[1] if len(rbt12) == 3 else None,
        "rbt12": rbt12[2] if len(rbt12) == 3 else None,
        "valor_irpj": tributos[0] if len(tributos) == 9 else None,
        "valor_csll": tributos[1] if len(tributos) == 9 else None,
        "valor_cofins": tributos[2] if len(tributos) == 9 else None,
        "valor_pis": tributos[3] if len(tributos) == 9 else None,
        "valor_cpp": tributos[4] if len(tributos) == 9 else None,
        "valor_icms": tributos[5] if len(tributos) == 9 else None,
        "valor_ipi": tributos[6] if len(tributos) == 9 else None,
        "valor_iss": tributos[7] if len(tributos) == 9 else None,
        "valor_total_das": tributos[8] if len(tributos) == 9 else None,
        "receita_auferida": receita_auferida[0] if len(receita_auferida) == 2 else None,
        "data_transmissao": transmissao,
        "recibo_transmissao": recibo,
        "autenticacao": autenticacao,
        "anexo": anexo,
        "anexo_origem": anexo_origem,
    }

    pendencias.extend(_validar(dados))
    dados["pendencias"] = pendencias
    return dados


def _validar(dados: dict) -> list[str]:
    """Conferencias aritmeticas que pegam erro de leitura/PDF estranho."""
    pendencias: list[str] = []

    soma = sum(
        dados.get(campo) or 0.0
        for campo in (
            "valor_irpj", "valor_csll", "valor_cofins", "valor_pis",
            "valor_cpp", "valor_icms", "valor_ipi", "valor_iss",
        )
    )
    total = dados.get("valor_total_das")
    if total is not None and abs(soma - total) > 0.02:
        pendencias.append(
            f"Soma dos tributos ({soma:.2f}) difere do total ({total:.2f})"
        )

    interno = dados.get("receita_interna")
    externo = dados.get("receita_externa")
    receita = dados.get("receita_total")
    if None not in (interno, externo, receita) and abs((interno + externo) - receita) > 0.02:
        pendencias.append("Receita interna + externa difere da receita total")

    return pendencias
