"""De endereço para arquivo, linha e função, pelo DWARF."""

from collections.abc import Iterable
from pathlib import Path
from typing import NamedTuple

from riscv_tools.process import QUICK, External, Tool

ADDR2LINE = "riscv32-unknown-elf-addr2line"


class Location(NamedTuple):
    """O ponto do código-fonte de um endereço.

    Parameters
    ----------
    file : str
        Arquivo, ou `??` quando o DWARF não diz.
    line : int
        Linha, ou 0.
    function : str
        Função, ou `??`.
    """

    file: str = "??"
    line: int = 0
    function: str = "??"


def parse(text: str) -> dict[int, Location]:
    """Lê a saída de `addr2line -a -f -C`.

    Parameters
    ----------
    text : str
        Três linhas por endereço: endereço, função e `arquivo:linha`.

    Returns
    -------
    dict of int to Location
        O ponto de cada endereço.
    """
    rows = text.splitlines()
    found: dict[int, Location] = {}
    for index in range(0, len(rows) - 2, 3):
        # O caminho pode ter espaços; o que sobra é o discriminador.
        where = rows[index + 2].partition(" (discriminator")[0]
        file, _, line = where.rpartition(":")
        number = int(line) if line.isdigit() else 0
        found[int(rows[index], 16)] = Location(file, number, rows[index + 1])
    return found


def locate(
    elf: Path, addresses: Iterable[int], addr2line: str = ADDR2LINE
) -> dict[int, Location]:
    """Procura o ponto do código-fonte de cada endereço.

    Parameters
    ----------
    elf : Path
        Programa compilado com `-g`.
    addresses : iterable of int
        Endereços, com repetições ou não.
    addr2line : str, optional
        O `addr2line` da toolchain.

    Returns
    -------
    dict of int to Location
        O ponto de cada endereço.
    """
    wanted = sorted(set(addresses))
    if not wanted:
        return {}
    done = Tool(addr2line).run(
        ["-a", "-f", "-C", "-e"],
        external=External((elf.resolve(),)),
        timeout=QUICK,
        input="".join(f"{address:#x}\n" for address in wanted),
        capture_output=True,
        text=True,
        check=True,
    )
    return parse(str(done.stdout))
