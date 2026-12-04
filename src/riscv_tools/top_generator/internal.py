"""Escreve as memórias dentro do núcleo no topo da placa.

O núcleo alcança por portas diretas a memória de instruções e a de dados
que não estão no barramento, e o topo dá a elas blocos do FPGA e liga as
portas do SoC. Sem os blocos o núcleo lê zero nessas memórias.
"""

from dataclasses import dataclass

from riscv_tools.top_generator import backends
from riscv_tools.top_generator.spec import TopSpec, external

FETCH_PORTS = (
    "i_rom_data => rom_data",
    "o_rom_addr2 => rom_addr2",
    "o_rom_rden2 => rom_rden2",
    "i_rom_data2 => rom_data2",
)
RAM_PORTS = (
    "o_ram_en => ram_en",
    "o_ram_wren => ram_wren",
    "o_ram_rden => ram_rden",
    "o_ram_addr => ram_addr",
    "o_ram_wdata => ram_wdata",
    "o_ram_byteena => ram_byteena",
    "i_ram_rdata => ram_rdata",
)


@dataclass(frozen=True)
class Block:
    """Os sinais e o corpo das memórias dentro do núcleo.

    Parameters
    ----------
    signals : list of str
        As declarações.
    body : str
        As instâncias e as atribuições.
    """

    signals: list[str]
    body: str


def soc_ports(spec: TopSpec) -> list[str]:
    """Monta as portas do SoC das memórias dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    list of str
        As portas diretas das instruções e as dos dados; vazia com os
        dois lados no barramento.
    """
    regions = external(spec)
    ports: list[str] = []
    if "rom" not in regions:
        ports += FETCH_PORTS
    if "ram" not in regions:
        ports += RAM_PORTS
    return ports


def _instructions() -> Block:
    """Escreve o bloco das instruções dentro do núcleo."""
    fields = {
        "size": "FLASH_STORAGE_BYTES",
        "halt": "flash_halt",
        "fetched": "rom_data",
    }
    signals = backends.template("direct_signals").format(**fields)
    return Block(
        signals.rstrip().split("\n"),
        backends.template("direct_body").format(**fields),
    )


def _data() -> Block:
    """Escreve o bloco dos dados dentro do núcleo."""
    signals = backends.template("core_ram_signals").rstrip().split("\n")
    return Block(signals, backends.template("core_ram_body"))


def blocks(spec: TopSpec) -> Block:
    """Escreve os lados que ficam dentro do núcleo.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    Block
        O bloco das instruções sem FLASH no barramento e o dos dados sem
        RAM nele; vazio com os dois no barramento.
    """
    regions = external(spec)
    found: list[Block] = []
    if "rom" not in regions:
        found.append(_instructions())
    if "ram" not in regions:
        found.append(_data())
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found),
    )
