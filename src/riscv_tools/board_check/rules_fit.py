"""A regra do cabimento, V11 a V13 e a V18 de coeficiente ausente.

A regra lê a plataforma e a placa e roda o estimador de `fit_estimate`
(seção 7 do plano), que é o único lugar que sabe o custo de um bloco. A
mesma função alimenta o `capacity.json` do `board generate`.
"""

from typing import Any, cast

from riscv_tools.board_check.context import Context
from riscv_tools.board_check.findings import Finding
from riscv_tools.board_schema import Board
from riscv_tools.calibration.profiles import (
    DEFAULT_HPM_COUNTERS,
    DEFAULT_HPM_WIDTH,
    parse_profile_name,
)
from riscv_tools.fit_estimate import (
    CacheSpec,
    Capacity,
    Estimate,
    HpmSpec,
    IsaSpec,
    MemorySpec,
    ProfileSpec,
    estimate,
)
from riscv_tools.fit_estimate.lut_cost import lut_check
from riscv_tools.fit_estimate.policy import Finding as PolicyFinding
from riscv_tools.fit_estimate.table import CalibrationTable
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_map.core import platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.external import external_list
from riscv_tools.memory_map.kinds import EXTERNAL
from riscv_tools.memory_map.parts import Part, data_parts, parts
from riscv_tools.memory_map.storage import lut_memories

BITS_PER_KBIT = 1024
# Periféricos da plataforma que a tabela de calibração separa.
TABLE_PERIPHERALS = {
    "CLINT": "CLINT",
    "PLIC": "PLIC_base",
    "UART": "UART",
    "DISPLAY": "DISPLAY",
    "FLASH_CTRL": "FLASH_CTRL",
}
# Larguras do barramento de dados, em bits, com controlador na tabela.
SDRAM_WIDTHS = (16, 32)


def _power_of_two(value: int) -> int:
    """Arredonda bytes ao tamanho que uma largura de endereço guarda.

    Parameters
    ----------
    value : int
        Os bytes.

    Returns
    -------
    int
        A menor potência de dois que não fica abaixo de `value`.
    """
    return 1 << max(0, (value - 1).bit_length())


def _cache_kbit(platform: dict[str, Any], key: str) -> float | None:
    """Lê o tamanho de uma cache da plataforma.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    key : str
        `icache` ou `dcache`.

    Returns
    -------
    float or None
        O tamanho em kbit, ou None quando a cache está desligada ou não
        existe.
    """
    memory = subdict(platform, "memory")
    entry = cast(dict[str, Any], memory.get(key) or {})
    if not entry.get("enabled"):
        return None
    return float(evaluate(entry["size_bits"])) / BITS_PER_KBIT


def _side_of(region: dict[str, Any]) -> str:
    """Nomeia o lado de uma região, `data` ou `instr`."""
    return "data" if region.get("kind") == "ram" else "instr"


def _single(
    platform: dict[str, Any], regions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Fica com as regiões dos lados que têm uma só memória."""
    split = {
        "data": bool(data_parts(platform)),
        "instr": bool(parts(platform)),
    }
    return [r for r in regions if not split[_side_of(r)]]


def _memory_bytes(
    platform: dict[str, Any],
) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Lista as memórias que a FPGA guarda em blocos de RAM.

    A memória de boot fica sempre dentro do core, e uma região emulada
    guarda uma potência de dois de bytes porque a largura de endereço, e
    não o tamanho, decide os blocos. Uma memória mantida em lógica
    (`storage: lut`) não ocupa bloco.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    tuple of (tuple of int, tuple of int)
        Os bytes de cada memória de instruções emulada e de cada memória
        de palavras de 32 bits (boot, dados e on-chip).
    """
    regions = platform_list(platform, "regions")
    memory = subdict(platform, "memory")
    words = _boot_words(regions)
    # Entre várias memórias de um lado, cada uma em blocos tem o seu.
    # As de dados e a de dentro do núcleo têm palavras de 32 bits.
    several = parts(platform)
    emulated = [
        p.storage_bytes for p in several if _emulated_part(p) and not p.direct
    ]
    words += [
        p.storage_bytes
        for p in several + data_parts(platform)
        if _emulated_part(p) and (p.direct or p.data)
    ]
    for region in _single(platform, regions[1:]):
        kind = _side_of(region)
        entry = cast(dict[str, Any], memory.get(kind) or {})
        size = _block_bytes(region, entry)
        wide = kind == "data" or not entry.get("external")
        (words if wide else emulated).extend(size)
    return tuple(emulated), tuple(words)


def _boot_words(regions: list[dict[str, Any]]) -> list[int]:
    """Dá os bytes de boot em blocos, nenhum quando em lógica."""
    if not regions or regions[0].get("storage") == "lut":
        return []
    return [evaluate(regions[0]["size"])]


def _emulated_part(part: Part) -> bool:
    """Diz se uma memória de instruções é emulada em blocos."""
    return part.device is None and part.storage != "lut"


def _block_bytes(region: dict[str, Any], entry: dict[str, Any]) -> list[int]:
    """Dá os bytes que uma região ocupa em blocos, um valor ou nada."""
    if entry.get("storage") == "lut":
        return []
    if entry.get("external") and entry.get("backend") != "emulado":
        return []
    return [_power_of_two(evaluate(region["size"]))]


def _sdram_width(ctx: Context) -> int:
    """Dá a largura da SDRAM da placa, ou 0 sem ela."""
    chip = ctx.chip_of("sdram")
    memory = ctx.board.memories.get("sdram")
    if chip is None or memory is None:
        return 0
    return int(chip.organization["width"]) * memory.chips


def _backends(ctx: Context) -> tuple[str, ...]:
    """Nomeia os controladores de dispositivo que a plataforma usa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa, para a largura da SDRAM.

    Returns
    -------
    tuple of str
        `sdram_16`, `sdram_32`, `nor` ou `sram`, sem repetições.
    """
    found: list[str] = []
    for use in ctx.used_devices().values():
        if use.device == "sdram":
            width = _sdram_width(ctx)
            if width in SDRAM_WIDTHS:
                found.append(f"sdram_{width}")
        elif use.device in ("nor", "sram"):
            found.append(str(use.device))
    return tuple(dict.fromkeys(found))


def profile_spec(ctx: Context) -> ProfileSpec:
    """Lê o perfil de uma plataforma como o estimador o vê.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    ProfileSpec
        Base, extensões, extras, tamanho do Zihpm, caches, periféricos,
        backends e memórias, em blocos e em lógica.
    """
    platform = ctx.platform
    base, extensions = parse_profile_name(str(platform["profile"]))
    emulated, words = _memory_bytes(platform)
    # Um bloco com `kind` é externo ao SoC, mesmo com um destes nomes.
    names = {
        str(item["name"])
        for item in platform_list(platform, "peripherals")
        if "kind" not in item
    }
    external = frozenset(
        variant.entity.upper()
        for item in external_list(platform)
        if (variant := EXTERNAL[str(item["kind"])].variant(item)) is not None
    )
    return ProfileSpec(
        isa=IsaSpec(
            base,
            extensions,
            frozenset(str(x) for x in platform.get("extras") or ()),
        ),
        hpm=HpmSpec(DEFAULT_HPM_COUNTERS, DEFAULT_HPM_WIDTH),
        caches=CacheSpec(
            _cache_kbit(platform, "icache"), _cache_kbit(platform, "dcache")
        ),
        peripherals=frozenset(
            term for name, term in TABLE_PERIPHERALS.items() if name in names
        )
        | external,
        backends=_backends(ctx),
        memories=MemorySpec(
            emulated_bytes=emulated,
            word_bytes=words,
            lut_memories=tuple(lut_memories(platform)),
        ),
    )


def capacity_of(board: Board) -> Capacity | None:
    """Lê as capacidades de uma placa para o estimador.

    Parameters
    ----------
    board : Board
        A placa.

    Returns
    -------
    Capacity or None
        As capacidades, ou None quando a placa não tem alguma delas.
    """
    res = board.resources
    bits = res.block_ram.bits_per_block
    totals = (
        res.logic.total,
        res.block_ram.total,
        res.multipliers.total,
        res.plls,
        bits,
    )
    if any(value is None for value in totals):
        return None
    return Capacity(
        logic_unit=res.logic.kind,
        logic=cast(int, res.logic.total),
        ram_blocks=cast(int, res.block_ram.total),
        bits_per_block=cast(int, bits),
        multipliers=cast(int, res.multipliers.total),
        plls=cast(int, res.plls),
        user_pins=res.user_pins,
    )


def estimate_context(ctx: Context) -> tuple[Estimate, Capacity] | None:
    """Estima o cabimento da plataforma na placa do contexto.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa e a tabela da família dela.

    Returns
    -------
    tuple of (Estimate, Capacity) or None
        A estimativa e as capacidades, ou None quando a família não tem
        tabela ou a placa não tem uma capacidade (a V18 diz isso).
    """
    capacity = capacity_of(ctx.board)
    table: CalibrationTable | None = ctx.table
    if table is None or capacity is None or "profile" not in ctx.platform:
        return None
    return (
        estimate(profile_spec(ctx), table, capacity, ctx.board.board),
        capacity,
    )


def _unpriced_lut(ctx: Context) -> list[PolicyFinding]:
    """Confere as memórias em lógica quando nada mais é estimado.

    A lógica delas é medida, então uma família sem calibração ainda
    recusa o que não cabe.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of PolicyFinding
        Os erros só das memórias.
    """
    capacity = capacity_of(ctx.board)
    if capacity is None:
        return []
    memories = lut_memories(ctx.platform)
    return lut_check(memories, 0, capacity, ctx.board.board)[1]


def rule_fit(ctx: Context) -> list[Finding]:
    """Confere se o perfil cabe na placa (V11 a V13).

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Os erros acima de 100 % de um recurso, os avisos acima de 85 % e
        a V18 de um coeficiente que a tabela não tem.
    """
    result = estimate_context(ctx)
    found = _unpriced_lut(ctx) if result is None else result[0].findings
    return [
        Finding(item.code, item.severity, item.message[2:]) for item in found
    ]


def _utilization(used: int | None, total: int) -> float | None:
    """Dá a fração usada, ou None sem número ou capacidade."""
    if used is None or total == 0:
        return None
    return round(used / total, 4)


def capacity_report(ctx: Context) -> dict[str, Any] | None:
    """Escreve a estimativa como o relatório do `board generate`.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa e a tabela da família dela.

    Returns
    -------
    dict of str to Any or None
        A placa, a unidade, os números de cada recurso e os achados, ou
        None quando não há o que estimar.
    """
    result = estimate_context(ctx)
    if result is None:
        return None
    outcome, capacity = result
    logic = None if outcome.logic is None else round(outcome.logic)
    return {
        "board": ctx.board.board,
        "family": ctx.family.family,
        "unit": capacity.logic_unit,
        "logic": {
            "estimated": logic,
            "total": capacity.logic,
            "utilization": _utilization(logic, capacity.logic),
        },
        "ram_blocks": {
            "estimated": outcome.blocks,
            "total": capacity.ram_blocks,
            "utilization": _utilization(outcome.blocks, capacity.ram_blocks),
        },
        "missing": list(outcome.missing),
        "findings": [item.message for item in outcome.findings],
    }
