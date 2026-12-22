"""As regras dos dispositivos de memória, V2, V3, V9, V10 e V19."""

from typing import Any

from riscv_tools.board_check.context import (
    BOARD_KEY,
    DEVICE_LABEL,
    DEVICE_OF,
    Context,
    Region,
)
from riscv_tools.board_check.findings import Finding, error, size_text
from riscv_tools.board_schema.platform_fields import MemoryUse
from riscv_tools.memory_choice import chip_split, sram_split
from riscv_tools.memory_map.core import platform_dict
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import parts
from riscv_tools.memory_map.validation import hex_text

# As larguras de dado, em bits, que cada controlador liga.
BACKEND_WIDTHS = {"sdram": (16, 32), "sram": (16, 32), "nor": (8, 16)}
WORD_BITS = 32


def _written_type(key: str, device: str) -> str:
    """Nomeia um dispositivo como o platform.yaml o escreve.

    Parameters
    ----------
    key : str
        `instr` ou `data` (com o índice, quando há várias memórias).
    device : str
        O dispositivo da memória.

    Returns
    -------
    str
        O segmento e o `type` dele.
    """
    segment = "data" if key.startswith("data") else "instructions"
    return f"memory.{segment}.type {'flash' if device == 'nor' else device}"


def rule_v3(ctx: Context) -> list[Finding]:
    """Relata um backend que pede um dispositivo que a placa não tem.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Um erro por memória cujo dispositivo a placa não carrega.
    """
    provided = sorted(DEVICE_OF[key] for key in ctx.board.memories)
    listing = ", ".join(provided) or "none"
    return [
        error(
            "V3",
            f"{_written_type(key, str(use.device))} is not provided by board "
            f"'{ctx.board.board}' (provides: {listing}); use type: emulated",
        )
        for key, use in ctx.used_devices().items()
        if BOARD_KEY[str(use.device)] not in ctx.board.memories
    ]


def _provided_types(ctx: Context) -> set[str]:
    """Lista os tipos de recurso que a placa provê.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    set of str
        As chaves de `memories`, mais `block_ram` e `vjtag` quando o
        dispositivo tem blocos de memória e a família tem o nó.
    """
    found = set(ctx.board.memories)
    if ctx.board.resources.block_ram.total != 0:
        found.add("block_ram")
    if ctx.family.virtual_jtag and ctx.board.jtag.chain:
        found.add("vjtag")
    return found


def _missing_types(ctx: Context) -> list[str]:
    """Lista os tipos pedidos que nem a V3 nem a placa cobrem.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of str
        Os tipos, ordenados.
    """
    reported = {
        BOARD_KEY[str(use.device)] for use in ctx.used_devices().values()
    }
    return sorted(set(ctx.needs) - _provided_types(ctx) - reported)


def _sizes(ctx: Context, device: str) -> list[int]:
    """Lista os tamanhos das regiões que um dispositivo realiza.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.
    device : str
        Um dispositivo do vocabulário da plataforma.

    Returns
    -------
    list of int
        Os bytes de cada região cuja memória usa o dispositivo.
    """
    used = ctx.used_devices()
    return [
        region.size
        for region in ctx.regions
        if region.memory in used and used[region.memory].device == device
    ]


def rule_v2(ctx: Context) -> list[Finding]:
    """Relata um requisito da plataforma que a placa não atende.

    Os requisitos são os `needs` dos componentes do topo e o total de
    bytes das regiões que cada dispositivo realiza. Uma região que
    sozinha é maior que o dispositivo é da V10.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Os erros.
    """
    name = ctx.fields.name
    board = ctx.board.board
    provided = sorted(_provided_types(ctx))
    listing = ", ".join(provided) or "none"
    found = [
        error(
            "V2",
            f"platform '{name}' requires {kind} but board '{board}' "
            f"provides: {listing}",
        )
        for kind in _missing_types(ctx)
    ]
    # Várias regiões no mesmo dispositivo dão um só erro.
    for device in dict.fromkeys(
        str(use.device) for use in ctx.used_devices().values()
    ):
        capacity = ctx.capacity(device)
        sizes = _sizes(ctx, device)
        if capacity is None or max(sizes, default=0) > capacity:
            continue
        if sum(sizes) > capacity:
            found.append(
                error(
                    "V2",
                    f"platform '{name}' requires {device} "
                    f"({size_text(sum(sizes))}) but board '{board}' "
                    f"provides {device} of {size_text(capacity)}",
                )
            )
    return found


def _window(
    ctx: Context,
    chip: dict[str, chip_split.ChipWindow],
    region: Region,
    use: MemoryUse | None,
) -> chip_split.ChipWindow | None:
    """Acha onde uma região fica na SDRAM dela.

    Só a SDRAM tem janela aqui. Entre várias memórias de um lado, ela é
    a do lado, qualquer que seja o segmento na SDRAM, e uma memória de
    instruções sem uma declarada vê o endereço do mapa.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.
    chip : dict of str to ChipWindow
        As janelas declaradas, por nome de região.
    region : Region
        A região.
    use : MemoryUse or None
        Como a região é realizada.

    Returns
    -------
    ChipWindow or None
        A janela, ou None sem ela.
    """
    if use is None or use.device != "sdram":
        return None
    if region.memory == "data":
        return chip.get(region.name)
    if region.memory.startswith("data"):
        return chip.get("DATA")
    found = chip.get("INSTR")
    if found is not None or not parts(ctx.platform):
        return found
    return chip_split.ChipWindow(
        region.name, region.base, region.size, region.base, 0, 0
    )


def _sram_window(ctx: Context, region: Region) -> chip_split.ChipWindow | None:
    """Acha onde uma região fica na sram que ela pode compartilhar."""
    side = "data" if region.memory.startswith("data") else "instr"
    use = sram_split.uses(ctx.platform).get(side)
    if use is None or region.memory != f"{side}{use.index or ''}":
        return None
    return chip_split.ChipWindow(
        region.name, use.base, use.size, use.offset, 0, 0
    )


def rule_v10(ctx: Context) -> list[Finding]:
    """Relata uma região maior que o dispositivo ou além do fim dele.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Um erro por região que não cabe.
    """
    used = ctx.used_devices()
    found: list[Finding] = []
    chip = chip_split.windows(ctx.platform)
    for region in ctx.regions:
        use = used.get(region.memory)
        capacity = None if use is None else ctx.capacity(str(use.device))
        window = _window(ctx, chip, region, use) or _sram_window(ctx, region)
        if (
            use is not None
            and capacity is not None
            and window
            and region.size <= capacity < window.end
        ):
            found.append(
                error(
                    "V10",
                    f"region {region.name} ends at byte "
                    f"{hex_text(window.end)} of the chip (offset "
                    f"{hex_text(window.offset)}), beyond the "
                    f"{size_text(capacity)} of board "
                    f"'{ctx.board.board}'",
                )
            )
        if use is not None and capacity is not None and region.size > capacity:
            label = DEVICE_LABEL[str(use.device)]
            found.append(
                error(
                    "V10",
                    f"region {region.name} {size_text(region.size)} exceeds "
                    f"{label} capacity {size_text(capacity)} of board "
                    f"'{ctx.board.board}'",
                )
            )
    return found


def _sector(ctx: Context) -> tuple[int, str] | None:
    """Acha o setor em que os bancos de instruções se alinham.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    tuple of (int, str) or None
        O setor e o texto que diz de onde ele vem, ou None quando a
        memória de instruções não tem nenhum.
    """
    rom = ctx.fields.memories.get("instr")
    if rom is None:
        return None
    if rom.backend == "dispositivo" and rom.device == "nor":
        chip = ctx.chip_of("nor")
        if chip is not None and chip.sector_bytes is not None:
            return chip.sector_bytes, f"NOR sector {{}} of chip {chip.chip}"
    if rom.backend == "emulado" and rom.sector_bytes is not None:
        return (
            rom.sector_bytes,
            "emulated sector {} (memory.instructions.sector_bytes)",
        )
    return None


def rule_v9(ctx: Context) -> list[Finding]:
    """Relata um banco de instruções que não começa num setor.

    O offset contado é o do início da região da memória de instruções,
    que é o offset 0 do chip.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Um erro por banco desalinhado.
    """
    sector = _sector(ctx)
    flash = platform_dict(ctx.platform, "instr_banks")
    if sector is None or not flash:
        return []
    size, where = sector
    start = {r.name: r.base for r in ctx.regions}.get(str(flash.get("region")))
    if start is None:
        return []
    found: list[Finding] = []
    banks: list[dict[str, Any]] = flash.get("banks") or []
    for bank in banks:
        offset = evaluate(bank["base"]) - start
        if offset % size:
            found.append(
                error(
                    "V9",
                    f"instruction bank {bank['name']} base {hex_text(offset)} "
                    f"is "
                    f"not a multiple of the {where.format(hex_text(size))}",
                )
            )
    return found


def _widths(ctx: Context) -> dict[str, int]:
    """Dá a largura de dado com que cada dispositivo usado é ligado.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    dict of str to int
        Os bits, por dispositivo, dos dispositivos que têm largura.
    """
    found: dict[str, int] = {}
    for use in ctx.used_devices().values():
        device = str(use.device)
        memory = ctx.board.memories.get(BOARD_KEY[device])
        chip = ctx.chip_of(device)
        if memory is None or device not in BACKEND_WIDTHS:
            continue
        if device == "sdram" and chip is not None:
            found[device] = chip.width * memory.chips
        elif memory.bus_width is not None:
            found[device] = memory.bus_width
    return found


def rule_v19(ctx: Context) -> list[Finding]:
    """Relata uma largura de barramento que o backend não fatia.

    Parameters
    ----------
    ctx : Context
        A plataforma contra uma placa.

    Returns
    -------
    list of Finding
        Um erro por dispositivo ligado com largura não suportada.
    """
    found: list[Finding] = []
    for device, width in _widths(ctx).items():
        supported = BACKEND_WIDTHS[device]
        if width in supported:
            continue
        listing = ", ".join(str(w) for w in supported)
        if width <= WORD_BITS and WORD_BITS % width == 0:
            need = f"needs {WORD_BITS // width} reads per word"
        else:
            need = f"does not divide the {WORD_BITS}-bit word"
        found.append(
            error(
                "V19",
                f"{device} bus_width {width} {need}; backend {device} "
                f"supports {listing}",
            )
        )
    return found
