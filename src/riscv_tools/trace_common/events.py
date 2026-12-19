"""O que um decodificador de trace reconstrói, em ordem."""

from typing import NamedTuple


class Retired(NamedTuple):
    """Uma instrução executada.

    Parameters
    ----------
    pc : int
        O endereço dela.
    """

    pc: int


class Trap(NamedTuple):
    """Uma exceção ou interrupção.

    Parameters
    ----------
    cause : int or None
        Valor de `mcause` sem o bit de interrupção; `None` quando o
        protocolo não o informa.
    interrupt : bool or None
        Se é interrupção, quando o protocolo o diz.
    value : int
        Valor do trap (`mtval`); 0 numa interrupção.
    epc : int or None
        Endereço da instrução interrompida, quando o trace o dá.
    """

    cause: int | None
    interrupt: bool | None
    value: int = 0
    epc: int | None = None


class Lost(NamedTuple):
    """Um buraco no trace.

    Parameters
    ----------
    reason : str
        Por que o caminho se interrompe.
    """

    reason: str


class Context(NamedTuple):
    """Privilégio, contexto e tempo informados pelo trace.

    Parameters
    ----------
    privilege : int
        Nível de privilégio.
    context : int
        Contexto, ou 0.
    time : int or None
        Carimbo de tempo, quando há.
    """

    privilege: int
    context: int = 0
    time: int | None = None


class DataAccess(NamedTuple):
    """Um acesso do trace de dados.

    Parameters
    ----------
    operation : str
        `load`, `store`, `atomic`, `cas-failure` ou `csr`.
    address : int or None
        Endereço do acesso ou número do CSR.
    value : int or None
        Valor lido ou escrito.
    size : int
        Bytes, ou 0 num CSR.
    operand : int or None
        Operando de uma atômica ou de um CSR.
    """

    operation: str
    address: int | None
    value: int | None
    size: int = 0
    operand: int | None = None


Event = Retired | Trap | Lost | Context | DataAccess
