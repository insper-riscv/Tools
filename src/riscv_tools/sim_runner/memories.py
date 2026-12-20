"""Dá à simulação do GHDL a pilha que as memórias dela pedem."""

import resource


def raise_stack_limit() -> None:
    """Sobe o limite flexível de pilha deste processo até o rígido.

    As memórias simuladas são vetores de sinais, e o GHDL as aloca na
    pilha. Com os 8 MiB usuais, uma memória de 1 MiB já encerra a
    simulação com código de saída 255 e sem mensagem. Os processos
    iniciados depois herdam o limite.
    """
    _soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
