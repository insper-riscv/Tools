"""Os campos do `config_pkg` que descrevem as janelas dos chips."""

from typing import TYPE_CHECKING, Any

from riscv_tools.mapping_access import subdict
from riscv_tools.memory_choice.chip_split import ChipWindow
from riscv_tools.memory_map.core import (
    platform_dict,
)
from riscv_tools.memory_map.layout import DATA, INSTR

if TYPE_CHECKING:
    from riscv_tools.config_package.config_pkg import Config


def sizes(platform: dict[str, Any], table: dict[str, int]) -> dict[str, int]:
    """Lê os bytes da memória de instruções e da memória de dados.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada.
    table : dict of {str: int}
        Os símbolos do mapa.

    Returns
    -------
    dict of {str: int}
        `INSTR` e `DATA`.
    """
    rom, ram = rom_ram(platform)
    return {INSTR: table[f"{rom}.size"], DATA: table[f"{ram}.size"]}


_MEMORY_WORDS = {"INSTR": "memória de instruções", "DATA": "memória de dados"}


def _chip_lines(prefix: str, window: ChipWindow | None) -> str:
    """Escreve as constantes VHDL do lugar de uma região no chip.

    Parameters
    ----------
    prefix : str
        `INSTR` ou `DATA`.
    window : ChipWindow or None
        A janela; None quando a plataforma não dá `offset`.

    Returns
    -------
    str
        Quatro constantes, cada uma com o comentário, cada uma depois de
        uma quebra de linha; vazio sem janela.
    """
    if window is None:
        return ""
    memory = _MEMORY_WORDS[prefix]
    rows = (
        (
            f"Byte do chip onde a {memory} começa (0 sem `offset`).",
            "CHIP_OFFSET",
            "natural",
            str(window.offset),
        ),
        (
            f"Bits baixos do endereço do SoC que percorrem a {memory}.",
            "CHIP_LOW_BITS",
            "natural",
            str(window.low_bits),
        ),
        (
            f"A {memory} usa uma constante nos bits altos, sem somador.",
            "CHIP_ALIGNED",
            "boolean",
            str(window.aligned).lower(),
        ),
        (
            f"Constante dos bits altos da {memory} (vale com CHIP_ALIGNED).",
            "CHIP_HIGH",
            "natural",
            str(window.fixed_high),
        ),
    )
    return "\n" + "\n".join(
        f"    -- {comment}\n"
        f"    constant {prefix}_{name:<13} : {kind:<8} := {value};"
        for comment, name, kind, value in rows
    )


def _flash_window(config: Config) -> str:
    """Escreve a constante da janela de instruções, em KiB.

    Parameters
    ----------
    config : Config
        As escolhas.

    Returns
    -------
    str
        `INSTR_WINDOW_KIB` com o comentário, que o roteador de regiões
        toma como janela; vazio quando a plataforma não declara
        `offset`, para o pacote continuar o padrão.
    """
    if not config.memory.windows:
        return ""
    kib = -(-config.memory.sizes.get(INSTR, 0) // 1024)
    return (
        "\n    -- Janela da memória de instruções que o roteador de regiões "
        "cobre, em KiB "
        "(o tamanho da região).\n"
        f"    constant INSTR_WINDOW_KIB    : natural    := {kib};"
    )


def chip_fields(config: Config) -> dict[str, str]:
    """Escreve os campos do template que levam as janelas do chip.

    Parameters
    ----------
    config : Config
        As escolhas.

    Returns
    -------
    dict of {str: str}
        `flash_chip` e `ram_chip`, vazios sem um `offset`.
    """
    return {
        "flash_chip": _flash_window(config)
        + _chip_lines("INSTR", config.memory.windows.get(INSTR)),
        "ram_chip": _chip_lines("DATA", config.memory.windows.get(DATA)),
    }


def vhdl_spec(platform: dict[str, Any]) -> dict[str, Any]:
    """Lê `generate.vhdl`, que nomeia as duas memórias."""
    wanted = platform_dict(platform, "generate")
    return subdict(wanted, "vhdl")


def rom_ram(platform: dict[str, Any]) -> tuple[str, str]:
    """Acha as regiões que são as duas memórias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma carregada, em que `generate.vhdl` ou `config` podem
        nomeá-las.

    Returns
    -------
    tuple of (str, str)
        O nome da região da memória de instruções e o da região da
        memória de dados (`INSTR` e `DATA` por padrão).
    """
    spec = vhdl_spec(platform)
    config = platform_dict(platform, "config")
    rom = spec.get("instr") or config.get("instr") or INSTR
    ram = spec.get("data") or config.get("data") or DATA
    return str(rom), str(ram)
