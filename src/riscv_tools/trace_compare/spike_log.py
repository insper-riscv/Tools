"""Lê o log de commit do Spike (`-l --log-commits`).

Uma linha de commit tem a forma

    core   0: 3 0x00000000 (0x000012b7) x5  0x00001000

com o nível de privilégio, o pc, a codificação e depois o que a
instrução escreveu: um registrador (`x5`), um acesso à memória (`mem
0xADDR [0xVALUE]`) e CSRs (`c832_mscratch 0x...`). As linhas de
desmontagem que o Spike imprime junto delas ficam de fora.
"""

import re
from dataclasses import replace
from pathlib import Path

from riscv_tools.trace_compare.model import (
    MemAccess,
    Retired,
    is_compressed,
)

_COMMIT = re.compile(
    r"^core\s+(?P<hart>\d+):\s+\d+\s+0x(?P<pc>[0-9a-f]+)\s+"
    r"\(0x(?P<insn>[0-9a-f]+)\)(?P<rest>.*)$"
)
_REG = re.compile(r"^x(\d+)$")
_LOAD_OPCODE, _AMO_OPCODE = 0x03, 0x2F
_DOUBLE = 3
_RV32 = 32
_LOAD_SIZE = {0: 1, 4: 1, 1: 2, 5: 2, 2: 4, 6: 4, 3: 8}
# Cargas de 16 bits, por (quadrante, funct3). As de funct3 3 leem 8
# bytes em RV64 e são as `c.flw` de 4 bytes em RV32.
_COMPRESSED_LOADS = {(0, 1): 8, (0, 2): 4, (2, 1): 8, (2, 2): 4}
_WIDE_LOADS = ((0, 3), (2, 3))
# Na Zcb o funct6 separa `c.lbu` das cargas de meia palavra.
_ZCB_LOADS = {0b100000: 1, 0b100001: 2}
# No Zcmp (`cm.pop`) cada acesso tem a largura do registrador.
_ZCMP = (2, 5)
_RV32_PC_DIGITS = 8


def _mem_size(insn: int, digits: int | None, xlen: int) -> int:
    """Dá os bytes de um acesso à memória.

    Parameters
    ----------
    insn : int
        A codificação da instrução.
    digits : int or None
        Os dígitos hexadecimais que o Spike imprime para um valor
        escrito, None numa leitura.
    xlen : int
        A largura dos registradores, 32 ou 64.

    Returns
    -------
    int
        O tamanho do acesso; uma escrita tem o do valor, uma leitura o
        da codificação.
    """
    if digits is not None:
        return max(digits // 2, 1)
    if is_compressed(insn):
        return _compressed_size(insn, xlen)
    if insn & 0x7F == _LOAD_OPCODE:
        return _LOAD_SIZE.get((insn >> 12) & 7, 4)
    if insn & 0x7F == _AMO_OPCODE:
        return 8 if (insn >> 12) & 7 == _DOUBLE else 4
    return 4


def _compressed_size(insn: int, xlen: int) -> int:
    """Dá os bytes de uma carga de instrução de 16 bits."""
    form = (insn & 0x3, (insn >> 13) & 7)
    if form == (0, 4):
        return _ZCB_LOADS.get(insn >> 10, 4)
    if form in _WIDE_LOADS:
        return 8 if xlen > _RV32 else 4
    if form == _ZCMP:
        return xlen // 8
    return _COMPRESSED_LOADS.get(form, 4)


def _parse_mem(
    insn: int, tokens: list[str], pos: int, xlen: int
) -> tuple[MemAccess, int]:
    """Lê o acesso à memória que começa numa palavra `mem`.

    Parameters
    ----------
    insn : int
        A codificação da instrução.
    tokens : list of str
        As palavras da linha depois da codificação.
    pos : int
        Onde está a palavra `mem`.
    xlen : int
        A largura dos registradores, 32 ou 64.

    Returns
    -------
    tuple
        O acesso e a posição da palavra depois dele.
    """
    address = int(tokens[pos + 1], 16)
    has_value = pos + 2 < len(tokens) and tokens[pos + 2].startswith("0x")
    text = tokens[pos + 2] if has_value else None
    digits = None if text is None else len(text) - 2
    access = MemAccess(
        write=text is not None,
        address=address,
        size=_mem_size(insn, digits, xlen),
        value=None if text is None else int(text, 16),
    )
    return access, pos + (3 if has_value else 2)


def _parse_rest(
    insn: int, tokens: list[str], xlen: int
) -> tuple[int | None, int | None, list[MemAccess]]:
    """Lê o que uma instrução escreveu, nas palavras depois do código.

    Parameters
    ----------
    insn : int
        A codificação da instrução.
    tokens : list of str
        As palavras da linha depois da codificação.
    xlen : int
        A largura dos registradores, 32 ou 64.

    Returns
    -------
    tuple
        O registrador de destino, o valor dele e os acessos à memória.
        Uma palavra sem o par no fim da linha é ignorada.
    """
    rd = rd_value = None
    accesses: list[MemAccess] = []
    pos = 0
    while pos + 1 < len(tokens):
        if tokens[pos] == "mem":
            access, pos = _parse_mem(insn, tokens, pos, xlen)
            accesses.append(access)
            continue
        match = _REG.match(tokens[pos])
        if match is not None and int(match.group(1)) != 0:
            rd, rd_value = int(match.group(1)), int(tokens[pos + 1], 16)
        pos += 2
    return rd, rd_value, accesses


def parse_spike_log(path: Path, hart: int = 0) -> list[Retired]:
    """Lê as instruções que um hart do Spike confirmou.

    Parameters
    ----------
    path : Path
        O log escrito com `-l --log=<path> --log-commits`.
    hart : int, optional
        O hart a ler.

    Returns
    -------
    list of Retired
        As instruções na ordem de commit.
    """
    records: list[Retired] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        match = _COMMIT.match(line)
        if match is None or int(match.group("hart")) != hart:
            continue
        insn = int(match.group("insn"), 16)
        xlen = _RV32 if len(match.group("pc")) <= _RV32_PC_DIGITS else 64
        rd, rd_value, accesses = _parse_rest(
            insn, match.group("rest").split(), xlen
        )
        # Numa AMO ou `cm.push` o projeto informa uma escrita; sem
        # escrita, uma das leituras.
        same = [a for a in accesses if a.write] or accesses
        mem = replace(same[0], also=tuple(same[1:])) if same else None
        records.append(
            Retired(
                len(records),
                int(match.group("pc"), 16),
                insn,
                rd,
                rd_value,
                mem,
            )
        )
    return records
