"""As conferências das memórias e das caches de uma plataforma."""

from typing import Any, cast

from riscv_tools.memory_choice.memory import (
    MAX_WINDOW_BITS,
    PAGE,
    WINDOWLESS_ROM_DEVICES,
    Memory,
    fits_window,
    mismatch_of,
    read,
    region_span,
    resolve,
    rom_device,
    window_bits,
)
from riscv_tools.memory_map.core import (
    Mismatch,
    peripheral_list,
    platform_dict,
)
from riscv_tools.memory_map.expressions import evaluate


def _window_problems(
    memory: Memory,
    rom: tuple[str, int, int] | None,
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Confere que cada região cabe numa janela alinhada da tag."""
    if not (memory.mem_l1i or memory.mem_l1d):
        return []
    if window_bits(rom, ram) is not None:
        return []
    return [
        mismatch_of(
            f"region {name} does not fit one aligned "
            f"{1 << (MAX_WINDOW_BITS - 20)} MiB window, "
            "which the tag of the caches needs"
        )
        for name, base, size in (r for r in (rom, ram) if r)
        if not fits_window([(name, base, size)], MAX_WINDOW_BITS)
    ]


def _bus_problems(memory: Memory) -> list[Mismatch]:
    """Confere que cada cache fica sobre uma memória no barramento.

    Parameters
    ----------
    memory : Memory
        A escolha.

    Returns
    -------
    list of Mismatch
        V-C1 quando a cache de instruções tem a memória de instruções
        dentro do núcleo e V-C2 quando a cache de dados tem a memória de
        dados dentro do núcleo, porque cada cache pertence a uma região
        e precisa dela no barramento (`MEM_INSTR_ON_BUS`,
        `MEM_DATA_ON_BUS`).
    """
    return [
        mismatch_of(f"{code} {name} needs memory.{side}.on_bus: true")
        for code, name, side, wrong in (
            (
                "V-C1",
                "icache",
                "instructions",
                memory.mem_l1i and not memory.instr_external,
            ),
            (
                "V-C2",
                "dcache",
                "data",
                memory.mem_l1d and not memory.data_external,
            ),
        )
        if wrong
    ]


def _cache_problems(
    memory: Memory,
    rom: tuple[str, int, int] | None,
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Confere o que as memórias no barramento e as tags impõem (V3).

    A janela do roteador de regiões do SoC segue o fim da memória de
    instruções, então o tamanho da memória de instruções não tem limite
    próprio.

    Parameters
    ----------
    memory : Memory
        A escolha.
    rom : tuple of (str, int, int) or None
        A região da memória de instruções, quando nomeada.
    ram : tuple of (str, int, int) or None
        A região da memória de dados, quando nomeada.

    Returns
    -------
    list of Mismatch
        Uma cache sobre uma memória fora do barramento e uma região que
        não cabe em nenhuma janela alinhada da tag da cache.
    """
    return _bus_problems(memory) + _window_problems(memory, rom, ram)


def _host_problems(
    memory: Memory,
    platform: dict[str, Any],
    ram: tuple[str, int, int] | None,
) -> list[Mismatch]:
    """Confere as palavras que o hospedeiro compartilha atrás da cache.

    Parameters
    ----------
    memory : Memory
        A escolha.
    platform : dict of {str: Any}
        A plataforma carregada.
    ram : tuple of (str, int, int) or None
        A região da memória de dados, quando nomeada.

    Returns
    -------
    list of Mismatch
        Uma cache precisa de `reserved.fromhost`, na última página da
        memória de dados, que a cache contorna.
    """
    if not (memory.mem_l1i or memory.mem_l1d):
        return []
    reserved = platform_dict(platform, "reserved")
    if "fromhost" not in reserved:
        return [
            mismatch_of(
                "a cache needs reserved.fromhost, the page it bypasses "
                "for the words the host writes"
            )
        ]
    if ram is None:
        return []
    last = (ram[1] + ram[2] - 1) // PAGE
    if evaluate(reserved["fromhost"]["base"]) // PAGE != last:
        return [
            mismatch_of(
                "reserved.fromhost is not in the last 4 KiB page of the "
                f"data memory {ram[0]}, the page a cache "
                "bypasses"
            )
        ]
    return []


def _legacy_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Recusa as flags externas antigas de `generate.vhdl` com `memory`.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um por `instr_external` ou `data_external` achado.
    """
    vhdl = cast(
        dict[str, Any], platform_dict(platform, "generate").get("vhdl") or {}
    )
    return [
        mismatch_of(
            f"generate.vhdl.{key} cannot sit beside memory, which derives it"
        )
        for key in ("instr_external", "data_external")
        if key in vhdl
    ]


def _flash_ctrl_problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Recusa o controlador FLASH sobre instruções gravadas só por JTAG.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Um quando `FLASH_CTRL` é um periférico e a memória de instruções
        é a sdram ou a sram, que o núcleo não consegue apagar nem
        programar, então o periférico não teria chip a comandar.
    """
    if rom_device(platform) not in WINDOWLESS_ROM_DEVICES:
        return []
    if any(p.get("name") == "FLASH_CTRL" for p in peripheral_list(platform)):
        return [
            mismatch_of(
                "FLASH_CTRL needs an instruction memory the core can "
                "program (nor or emulated); one in the sdram or the sram "
                "is written only through the debug port"
            )
        ]
    return []


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere a escolha de memória contra o mapa.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of Mismatch
        Vazio quando a plataforma não tem `memory` ou ela é válida.
    """
    memory, found = read(platform)
    if memory is None or found:
        return found
    rom = region_span(platform, "instr")
    ram = region_span(platform, "data")
    return (
        _legacy_problems(platform)
        + _cache_problems(memory, rom, ram)
        + _host_problems(memory, platform, ram)
        + _flash_ctrl_problems(platform)
    )


def notes(platform: dict[str, Any]) -> list[str]:
    """Lista as observações que a escolha merece, que não são erros.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.

    Returns
    -------
    list of str
        Os pinos que nenhum grupo tem, os papéis obrigatórios sem pino e
        o caminho que os periféricos precisam em toda combinação.
    """
    found = [str(note) for note in platform.get("_group_notes", [])]
    if resolve(platform) is not None and peripheral_list(platform):
        found.append(
            "peripherals need the external bus path to the "
            "interconnect in every combination"
        )
    return found
