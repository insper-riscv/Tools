"""Dá à simulação do GHDL a pilha que as memórias dela pedem."""

import resource


def raise_stack_limit() -> None:
    """Raise the soft stack limit of this process to the hard one.

    The simulated memories are signal arrays, and GHDL allocates them on
    the stack. With the usual 8 MiB a memory of 1 MiB already ends the
    simulation with exit code 255 and no message. The processes started
    afterwards inherit the limit.
    """
    _soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    resource.setrlimit(resource.RLIMIT_STACK, (hard, hard))
