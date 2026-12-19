"""O ponto de encaixe do decodificador de cada protocolo.

Cada protocolo é um pacote com um submódulo `protocol` que tem a função
`decode(data, program, settings, options)`, onde `options` é o mapa das
opções `--option CHAVE=VALOR` e a volta é a sequência de eventos.
"""

import importlib
from collections.abc import Callable, Iterable, Mapping
from typing import cast

from riscv_tools.trace_common.events import Event
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.settings import TraceSettings

PACKAGES = {"ETRACE": "riscv_tools.etrace", "NTRACE": "riscv_tools.ntrace"}
# `decode(data, program, settings, options)` de um protocolo.
Decode = Callable[
    [bytes, Program, TraceSettings, Mapping[str, str]], Iterable[Event]
]


def decoder(protocol: str) -> Decode:
    """Carrega o decodificador de um protocolo.

    Parameters
    ----------
    protocol : str
        `ETRACE` ou `NTRACE`.

    Returns
    -------
    Decode
        A função `decode` do protocolo.

    Raises
    ------
    ValueError
        O pacote do protocolo não existe.
    """
    name = f"{PACKAGES[protocol]}.protocol"
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as error:
        raise ValueError(f"no decoder for {protocol}") from error
    return cast("Decode", module.decode)
