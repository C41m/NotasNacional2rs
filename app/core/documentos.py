"""Normalização e validação de documentos fiscais (CPF/CNPJ)."""
import re


def apenas_digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


def _digito_cnpj(base: str, pesos: list[int]) -> int:
    soma = sum(int(digito) * peso for digito, peso in zip(base, pesos))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def validar_cnpj(valor: str | None) -> bool:
    cnpj = apenas_digitos(valor)
    if len(cnpj) != 14 or len(set(cnpj)) == 1:
        return False
    primeiro = _digito_cnpj(cnpj[:12], [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    segundo = _digito_cnpj(cnpj[:13], [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2])
    return cnpj[12] == str(primeiro) and cnpj[13] == str(segundo)


def validar_cpf(valor: str | None) -> bool:
    cpf = apenas_digitos(valor)
    if len(cpf) != 11 or len(set(cpf)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        resto = (soma * 10) % 11
        digito = 0 if resto == 10 else resto
        if cpf[tamanho] != str(digito):
            return False
    return True


def validar_documento(tipo: str, valor: str | None) -> bool:
    if tipo == "PJ":
        return validar_cnpj(valor)
    if tipo == "PF":
        return validar_cpf(valor)
    return False
