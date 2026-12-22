"""As memórias que o FPGA guarda em lógica (`storage: lut`).

`storage` é uma chave do segmento `emulated` ou `onchip` de
`memory.instructions` e de `memory.data`, e de `memory.boot`. Sem ela,
ou com `block`, a memória fica em blocos de RAM. Com `lut` ela fica em
LUT ou MLAB, e quem gera o topo, confere o cabimento ou alcança a
memória de dados pela JTAG pergunta aqui.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.mapping_access import subdict
from riscv_tools.memory_map.core import Mismatch, platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.flash_origin import flash_storage
from riscv_tools.memory_map.parts import data_parts, parts

LUT = "lut"
# O que a memória faz, que decide como ela é construída em lógica: a
# primeira de instruções é regravada pela JTAG (memória de dados com
# duas leituras), as demais de instruções e a BOOT_MEMORY são memória de
# instruções e a de dados é memória de dados com habilita de byte.
LOADED = "loaded"
INSTR = "instr"
DATA = "data"


@dataclass(frozen=True)
class LutMemory:
    """Uma memória emulada em lógica.

    Parameters
    ----------
    use : str
        `loaded`, `instr` ou `data`.
    storage_bytes : int
        Os bytes que ela ocupa, uma potência de dois.
    """

    use: str
    storage_bytes: int


def _power_of_two(value: int) -> int:
    """Dá a menor potência de dois que cobre `value`."""
    return 1 << max(0, (value - 1).bit_length())


def _entry(platform: dict[str, Any], key: str) -> dict[str, Any]:
    """Lê `memory.instr` ou `memory.data`; vazio sem a escolha."""
    memory = subdict(platform, "memory")
    return cast("dict[str, Any]", memory.get(key) or {})


def lut_memories(platform: dict[str, Any]) -> list[LutMemory]:
    """Lista as memórias da plataforma que ficam em lógica.

    A primeira de instruções ocupa o armazenamento de uma memória de
    instruções (`flash_storage`); a de dados, o tamanho dela; a
    BOOT_MEMORY, o tamanho dela.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of LutMemory
        A BOOT_MEMORY, a primeira de instruções, as outras e a de dados,
        só as que pedem `storage: lut`.
    """
    regions = platform_list(platform, "regions")
    several = parts(platform)
    found: list[LutMemory] = []
    if regions and regions[0].get("storage") == LUT:
        size = _power_of_two(evaluate(regions[0]["size"]))
        found.append(LutMemory(INSTR, size))
    if _entry(platform, "instr").get("storage") == LUT:
        if several:
            size = several[0].storage_bytes
        else:
            base = evaluate(regions[1]["base"])
            size = flash_storage(base, evaluate(regions[1]["size"])).size
        found.append(LutMemory(LOADED, size))
    found += [
        LutMemory(INSTR, part.storage_bytes)
        for part in several[1:]
        if part.storage == LUT
    ]
    return found + _data_memories(platform, regions)


def _data_memories(
    platform: dict[str, Any], regions: list[dict[str, Any]]
) -> list[LutMemory]:
    """Lista as memórias de dados em lógica, uma ou entre várias."""
    listed = data_parts(platform)
    if listed:
        return [
            LutMemory(DATA, part.storage_bytes)
            for part in listed
            if part.storage == LUT
        ]
    if _entry(platform, "data").get("storage") != LUT:
        return []
    return [LutMemory(DATA, _power_of_two(evaluate(regions[2]["size"])))]


def uses_lut(platform: dict[str, Any]) -> bool:
    """Diz se alguma memória da plataforma fica em lógica.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    bool
        True com ao menos uma memória `storage: lut`.
    """
    return bool(lut_memories(platform))


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Recusa a memória em lógica onde o alvo não a tem.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Mismatch
        O alvo ASIC com `storage: lut`, cujas memórias são macros.
    """
    if platform.get("target") != "asic" or not uses_lut(platform):
        return []
    detail = "an ASIC platform has memory macros: remove storage: lut"
    return [Mismatch("memory", "", detail)]
