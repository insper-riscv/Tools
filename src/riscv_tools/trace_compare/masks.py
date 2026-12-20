"""O que uma comparação pode deixar de fora, e o que depende disso.

Alguns valores diferem entre o Spike e o design sem haver defeito: o
timer, os contadores, um periférico que o Spike não tem. A pessoa os
nomeia, a comparação pula o valor e informa quantos pulou. Tudo o que é
calculado a partir de um valor pulado também é pulado (contaminação),
para que uma leitura mascarada não apareça depois como defeito falso.
"""

from dataclasses import dataclass

from riscv_tools.trace_compare.model import Retired, is_compressed

CSR_NAMES = {
    "cycle": 0xC00,
    "time": 0xC01,
    "instret": 0xC02,
    "cycleh": 0xC80,
    "timeh": 0xC81,
    "instreth": 0xC82,
    "mcycle": 0xB00,
    "minstret": 0xB02,
    "mcycleh": 0xB80,
    "minstreth": 0xB82,
    "mip": 0x344,
}
MRET = 0x30200073
_OP, _OP_IMM, _LOAD, _STORE = 0x33, 0x13, 0x03, 0x23
_BRANCH, _JALR, _SYSTEM, _AMO = 0x63, 0x67, 0x73, 0x2F
# As instruções de palavra do RV64 (`addw`, `addiw` e as outras).
_OP_32, _OP_IMM_32 = 0x3B, 0x1B
_CSR_REG_FORMS = (1, 2, 3)
_CSR_IMM_FORMS = (5, 6, 7)


@dataclass(frozen=True)
class Masks:
    """Os valores que uma comparação não compara.

    Attributes
    ----------
    csrs : frozenset of int
        Números dos CSRs cujas leituras não são comparadas.
    mmio : tuple of (int, int)
        (base, tamanho) dos intervalos cujas cargas não são comparadas;
        o Spike precisa tê-los como memória, ou dá trap no acesso.
    interrupts : bool
        Pula cada tratador de interrupção do design, do registro marcado
        "intr" até o `mret` dele.
    """

    csrs: frozenset[int] = frozenset()
    mmio: tuple[tuple[int, int], ...] = ()
    interrupts: bool = False


def parse_csrs(text: str) -> frozenset[int]:
    """Lê uma lista de nomes ou números de CSR separada por vírgulas.

    Parameters
    ----------
    text : str
        Por exemplo `time,mip,0x7c0`.

    Returns
    -------
    frozenset of int
        Os números dos CSRs.

    Raises
    ------
    ValueError
        Uma palavra não é um nome conhecido nem um número.
    """
    found: set[int] = set()
    for word in filter(None, (w.strip() for w in text.split(","))):
        found.add(CSR_NAMES[word] if word in CSR_NAMES else int(word, 0))
    return frozenset(found)


def parse_range(text: str) -> tuple[int, int]:
    """Lê um intervalo `BASE:SIZE`.

    Parameters
    ----------
    text : str
        Por exemplo `0x10000000:0x1000`.

    Returns
    -------
    tuple of int
        A base e o tamanho.

    Raises
    ------
    ValueError
        O texto não são dois números separados por dois-pontos.
    """
    base, size = text.split(":")
    return int(base, 0), int(size, 0)


def csr_read(record: Retired) -> int | None:
    """Dá o CSR que um registro lê no registrador de destino.

    Parameters
    ----------
    record : Retired
        A instrução.

    Returns
    -------
    int or None
        O número do CSR, None para um registro que não é um acesso a CSR
        que escreve um registrador.
    """
    funct3 = (record.insn >> 12) & 7
    is_csr = record.insn & 0x7F == _SYSTEM and funct3 in (
        *_CSR_REG_FORMS,
        *_CSR_IMM_FORMS,
    )
    if not is_csr or record.rd is None or is_compressed(record.insn):
        return None
    return record.insn >> 20


def in_ranges(address: int, ranges: tuple[tuple[int, int], ...]) -> bool:
    """Diz se um endereço está dentro de um dos intervalos.

    Parameters
    ----------
    address : int
        O endereço em bytes.
    ranges : tuple of (int, int)
        Os pares (base, tamanho).

    Returns
    -------
    bool
        True quando está.
    """
    return any(base <= address < base + size for base, size in ranges)


def sources(insn: int) -> tuple[int, ...]:
    """Dá os registradores que uma instrução de 32 bits lê.

    Parameters
    ----------
    insn : int
        A codificação.

    Returns
    -------
    tuple of int
        Os registradores fonte, sem o x0.
    """
    opcode, funct3 = insn & 0x7F, (insn >> 12) & 7
    rs1, rs2 = (insn >> 15) & 31, (insn >> 20) & 31
    csr_reg = opcode == _SYSTEM and funct3 in _CSR_REG_FORMS
    if opcode in (_OP, _OP_32, _STORE, _BRANCH, _AMO):
        regs: tuple[int, ...] = (rs1, rs2)
    elif opcode in (_OP_IMM, _OP_IMM_32, _LOAD, _JALR) or csr_reg:
        regs = (rs1,)
    else:
        regs = ()
    return tuple(reg for reg in regs if reg)


def is_branch(insn: int) -> bool:
    """Diz se uma instrução escolhe o próximo pc pelos registradores.

    Parameters
    ----------
    insn : int
        A codificação.

    Returns
    -------
    bool
        True para um desvio condicional e para o `jalr`.
    """
    return insn & 0x7F in (_BRANCH, _JALR)
