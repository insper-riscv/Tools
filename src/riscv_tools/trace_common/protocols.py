"""O ponto de encaixe do decodificador de cada protocolo.

Cada protocolo é um pacote com um submódulo `protocol` que tem a função
`decode(data, program, settings, options)`, onde `options` é o mapa das
opções `--option CHAVE=VALOR` e a volta é a sequência de eventos.
"""

import importlib
from collections.abc import Iterable, Mapping
from typing import Protocol, cast

from riscv_tools.trace_common.events import Event
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.settings import TraceSettings

PACKAGES = {"ETRACE": "riscv_tools.etrace", "NTRACE": "riscv_tools.ntrace"}


class Decoder(Protocol):
    """O que o submódulo `protocol` de um protocolo oferece."""

    def decode(
        self,
        data: bytes,
        program: Program,
        settings: TraceSettings,
        options: Mapping[str, str],
    ) -> Iterable[Event]:
        """Reconstrói a execução.

        Parameters
        ----------
        data : bytes
            O trace como foi gravado.
        program : Program
            O programa que rodou.
        settings : TraceSettings
            O trace da plataforma.
        options : mapping of str to str
            Opções próprias do protocolo.

        Returns
        -------
        iterable of Event
            A execução, em ordem.
        """
        ...


def decoder(protocol: str) -> Decoder:
    """Carrega o decodificador de um protocolo.

    Parameters
    ----------
    protocol : str
        `ETRACE` ou `NTRACE`.

    Returns
    -------
    Decoder
        O módulo do protocolo.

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
    return cast("Decoder", module)
