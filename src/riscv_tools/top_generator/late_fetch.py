"""Alinha a busca de instrução na RAM quando não há cache de instruções.

A ponte de busca do SoC sem a cache toma o dado no ciclo do `ready`. A
SDRAM sozinha o mostra ali (`early_rdata`, ver
`riscv_tools.top_generator.sdram`), mas a SRAM, a RAM emulada e o
decodificador de faixas só o trocam na borda do avanço. Para eles um
registro do topo fica entre o SoC e a porta de instruções de RAM.
"""

from typing import Any, cast

from riscv_tools.memory_map import memory, sram_split
from riscv_tools.memory_map.parts import data_parts
from riscv_tools.top_generator import backends
from riscv_tools.top_generator.segments import Block
from riscv_tools.top_generator.spec import TopSpec


def needed(spec: TopSpec) -> bool:
    """Diz se o topo precisa do registro na busca da RAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    bool
        True sem a cache de instruções, com `fetch` nos dados e a RAM em
        várias memórias, emulada ou na SRAM.
    """
    choice = memory.resolve(spec.platform)
    if choice is None or choice.has_icache:
        return False
    entry = cast(dict[str, Any], spec.platform["memory"].get("ram") or {})
    if not entry.get("fetch"):
        return False
    several = bool(data_parts(spec.platform))
    several = several or entry.get("backend") == "emulado"
    return several or "ram" in sram_split.uses(spec.platform)


def soc_face(spec: TopSpec) -> str:
    """Dá o prefixo dos sinais da porta de instruções de RAM do SoC.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    str
        `rf` com o registro e `ri` sem ele.
    """
    return "rf" if needed(spec) else "ri"


def block(spec: TopSpec) -> Block:
    """Escreve o registro da busca na RAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.

    Returns
    -------
    Block
        Os sinais e o corpo; vazios quando o topo não o precisa.
    """
    if not needed(spec):
        return Block([], "")
    signals = backends.template("late_fetch_signals").rstrip().split("\n")
    return Block(signals, backends.template("late_fetch_body"))
