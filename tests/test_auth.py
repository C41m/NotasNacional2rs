"""Checks executaveis com `python tests/test_auth.py` (sem pytest)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.auth import hash_senha, verificar_senha, nova_sessao


def test_hash_nao_e_texto_simples():
    hashed = hash_senha("senha-de-teste")
    assert hashed != "senha-de-teste"
    assert hashed.startswith("pbkdf2_sha256$600000$")


def test_verificacao_certa_e_errada():
    hashed = hash_senha("senha-de-teste")
    assert verificar_senha("senha-de-teste", hashed) is True
    assert verificar_senha("outra-senha", hashed) is False
    assert verificar_senha("senha-de-teste", "lixo") is False


def test_token_opaco():
    token = nova_sessao()
    assert len(token) >= 43
    assert token != nova_sessao()


if __name__ == "__main__":
    test_hash_nao_e_texto_simples()
    test_verificacao_certa_e_errada()
    test_token_opaco()
    print("test_auth.py: OK")
