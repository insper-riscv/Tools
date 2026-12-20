"""Lê o arquivo de trace do testbench do Core (formato RVFI).

Uma linha por ciclo que aposenta ou causa trap, 21 colunas separadas por
espaço, em hexadecimal minúsculo sem `0x`:

    order valid insn trap halt intr mode ixl rs1_addr rs2_addr
    rs1_rdata rs2_rdata rd_addr rd_wdata pc_rdata pc_wdata mem_addr
    mem_rmask mem_wmask mem_rdata mem_wdata

Uma linha com `valid` é uma instrução aposentada; uma linha com `trap` e
sem `valid` é uma instrução que tomou uma exceção síncrona, da qual só
valem `insn` e `pc_rdata`. O tamanho do acesso é o número de bits da
máscara de bytes, e o valor é a palavra deslocada até o bit mais baixo
da máscara.
"""

from pathlib import Path

from riscv_tools.trace_compare.hw_trace import TraceFormatError
from riscv_tools.trace_compare.model import MemAccess, Retired

_COLUMNS = 21
(
    _ORDER,
    _VALID,
    _INSN,
    _TRAP,
    _HALT,
    _INTR,
    _MODE,
    _IXL,
    _RS1_ADDR,
    _RS2_ADDR,
    _RS1_RDATA,
    _RS2_RDATA,
    _RD_ADDR,
    _RD_WDATA,
    _PC_RDATA,
    _PC_WDATA,
    _MEM_ADDR,
    _MEM_RMASK,
    _MEM_WMASK,
    _MEM_RDATA,
    _MEM_WDATA,
) = range(_COLUMNS)


def _access(cols: list[int]) -> MemAccess | None:
    """Transforma as colunas de memória de uma linha num acesso.

    Parameters
    ----------
    cols : list of int
        As colunas da linha, já lidas como números.

    Returns
    -------
    MemAccess or None
        O acesso, None quando as duas máscaras de bytes são zero.
    """
    write = cols[_MEM_WMASK] != 0
    mask = cols[_MEM_WMASK] if write else cols[_MEM_RMASK]
    if mask == 0:
        return None
    low = (mask & -mask).bit_length() - 1
    size = mask.bit_count()
    word = cols[_MEM_WDATA]
    value = (word >> (8 * low)) & ((1 << (8 * size)) - 1)
    return MemAccess(
        write=write,
        address=cols[_MEM_ADDR],
        size=size,
        value=value if write else None,
    )


def _event(cols: list[int]) -> str:
    """Dá o evento que uma linha marca.

    Parameters
    ----------
    cols : list of int
        As colunas da linha.

    Returns
    -------
    str
        `trap` numa exceção, `intr` na primeira instrução de um
        tratador, "" nos outros casos.
    """
    if cols[_TRAP] and not cols[_VALID]:
        return "trap"
    return "intr" if cols[_INTR] else ""


def _line(text: str, number: int, index: int) -> Retired:
    """Lê uma linha do arquivo.

    Parameters
    ----------
    text : str
        A linha.
    number : int
        A linha do arquivo, para o erro.
    index : int
        Posição do registro no trace.

    Returns
    -------
    Retired
        A instrução.

    Raises
    ------
    TraceFormatError
        A linha não tem 21 colunas hexadecimais.
    """
    words = text.split()
    if len(words) != _COLUMNS:
        raise TraceFormatError(
            f"line {number}: {len(words)} columns, expected {_COLUMNS}"
        )
    try:
        cols = [int(word, 16) for word in words]
    except ValueError as err:
        raise TraceFormatError(f"line {number}: not hexadecimal") from err
    event = _event(cols)
    retired = event != "trap"
    rd = cols[_RD_ADDR] if retired and cols[_RD_ADDR] else None
    return Retired(
        index=index,
        pc=cols[_PC_RDATA],
        insn=cols[_INSN],
        rd=rd,
        rd_value=cols[_RD_WDATA] if rd is not None else None,
        mem=_access(cols) if retired else None,
        event=event,
    )


def parse_rvfi_trace(path: Path) -> list[Retired]:
    """Lê o arquivo de trace do testbench do Core.

    Parameters
    ----------
    path : Path
        O arquivo, uma linha por ciclo que aposenta ou causa trap.

    Returns
    -------
    list of Retired
        As instruções na ordem de aposentadoria.

    Raises
    ------
    TraceFormatError
        Uma linha não segue o formato.
    """
    records: list[Retired] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for number, text in enumerate(lines, start=1):
        if text.strip():
            records.append(_line(text, number, len(records)))
    return records
