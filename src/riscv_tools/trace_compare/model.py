"""Os registros a que os dois lados de uma comparação são reduzidos."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MemAccess:
    """Um acesso à memória de dados de uma instrução.

    Attributes
    ----------
    write : bool
        True numa escrita, False numa leitura.
    address : int
        Endereço em bytes do acesso.
    size : int
        Bytes acessados (1, 2, 4 ou 8).
    value : int or None
        O que uma escrita escreve. None numa leitura, cujo valor é o
        escrito no registrador de destino.
    also : tuple of MemAccess
        Os outros acessos da mesma instrução no log do Spike (numa AMO
        ou num `cm.push`). O design pode informar qualquer um deles.
    """

    write: bool
    address: int
    size: int
    value: int | None = None
    also: tuple[MemAccess, ...] = ()


@dataclass(frozen=True)
class Retired:
    """Uma instrução aposentada.

    Attributes
    ----------
    index : int
        Posição no próprio trace, a partir de 0.
    pc : int
        Endereço da instrução.
    insn : int
        Codificação; uma instrução comprimida mantém os 16 bits.
    rd : int or None
        Registrador de destino, None quando não escreve nenhum (x0
        incluso).
    rd_value : int or None
        Valor escrito em rd.
    mem : MemAccess or None
        O acesso a dados, quando há um.
    event : str
        "" numa instrução simples, "trap" numa que causou trap e "intr"
        na primeira de um tratador de interrupção.
    """

    index: int
    pc: int
    insn: int
    rd: int | None = None
    rd_value: int | None = None
    mem: MemAccess | None = None
    event: str = ""


@dataclass(frozen=True)
class Divergence:
    """O primeiro ponto em que os dois traces diferem.

    Attributes
    ----------
    index : int
        Posição da instrução no trace de referência.
    field : str
        O que difere: pc, insn, rd, rd_value, mem, mem_value ou length.
    spike : Retired or None
        O registro de referência, None quando a referência acabou antes.
    hw : Retired or None
        O registro do design, None quando ele acabou antes.
    note : str
        O que a pessoa precisa para ler a diferença, como o valor
        mascarado de que a instrução depende.
    """

    index: int
    field: str
    spike: Retired | None
    hw: Retired | None
    note: str = ""


_LENGTH_BITS = 0b11


def is_compressed(insn: int) -> bool:
    """Diz se uma codificação é uma instrução de 16 bits.

    Parameters
    ----------
    insn : int
        A codificação; só os dois bits baixos são lidos.

    Returns
    -------
    bool
        True quando os dois bits baixos não estão ambos em 1.
    """
    return insn & _LENGTH_BITS != _LENGTH_BITS
