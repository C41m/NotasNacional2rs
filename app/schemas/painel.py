from pydantic import BaseModel


class PainelResumoOut(BaseModel):
    """Resumo restrito à empresa da sessão — sem totais globais do sistema."""
    total_notas: int
    total_valor_servico: float
    total_iss: float
    notas_prestadas: int
    notas_tomadas: int
