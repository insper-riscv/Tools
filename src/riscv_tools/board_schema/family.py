"""Lê um arquivo de família (`boards/families/<family>.yaml`)."""

from typing import Any

from riscv_tools.board_schema.fields import (
    Section,
    finish,
    open_section,
    present,
)
from riscv_tools.board_schema.model import (
    BlockRam,
    Family,
    FamilyFeatures,
    FamilyNames,
    PllSpec,
)
from riscv_tools.quartus_values import QuartusValueError, clock_node_pattern

LOGIC_UNITS = ("alm", "le")
PLL_IPS = ("altera_pll", "altpll")
ONCHIP_FLASH_IPS = ("altera_onchip_flash",)
VCO_BOUNDS = 2


def _pll(parent: Section) -> PllSpec | None:
    """Lê a seção `pll`.

    Parameters
    ----------
    parent : Section
        A família.

    Returns
    -------
    PllSpec or None
        O PLL, None quando a seção é inválida.
    """
    pll = parent.section("pll")
    if pll is None:
        return None
    ip = pll.text("ip", choices=PLL_IPS)
    vco = pll.items("vco_mhz")
    pattern = pll.text("clock_node_pattern")
    outputs = pll.integer("outputs_max", minimum=1)
    pll.done()
    if pattern is not None:
        try:
            clock_node_pattern(pattern, "clock_node_pattern")
        except QuartusValueError as error:
            pll.fail("clock_node_pattern", str(error))
            return None
    numbers = [v for v in vco if isinstance(v, int | float)]
    if len(vco) != VCO_BOUNDS or len(numbers) != VCO_BOUNDS:
        pll.fail("vco_mhz", "must be [min, max]")
        return None
    if numbers[0] > numbers[1]:
        pll.fail("vco_mhz", "must be [min, max] with min not above max")
        return None
    if ip is None or pattern is None or outputs is None:
        return None
    return PllSpec(
        ip, (float(numbers[0]), float(numbers[1])), pattern, outputs
    )


def _fmax(parent: Section) -> dict[str, float | None]:
    """Lê a frequência medida de cada grau de velocidade.

    Parameters
    ----------
    parent : Section
        A família.

    Returns
    -------
    dict of str to float or None
        A frequência do core em MHz, pelo grau de velocidade.
    """
    fmax = parent.section("fmax")
    if fmax is None:
        return {}
    grades = fmax.section("core_mhz_by_grade")
    fmax.done()
    if grades is None:
        return {}
    found = {
        key: grades.number(key, nullable=True, minimum=0)
        for key in grades.names()
    }
    grades.done()
    return found


def _block_ram(parent: Section) -> tuple[str | None, int | None]:
    """Lê a seção `block_ram`.

    Parameters
    ----------
    parent : Section
        A família.

    Returns
    -------
    tuple of (str or None, int or None)
        O tipo do bloco e seus bits.
    """
    block = parent.section("block_ram")
    if block is None:
        return None, None
    kind = block.text("kind")
    bits = block.integer("bits_per_block", minimum=1)
    block.done()
    return kind, bits


def _options(top: Section) -> tuple[str | None, bool, tuple[str, ...]]:
    """Lê os opcionais (calibração, slew rate e linhas do QSF)."""
    calibration = top.text("calibration", required=False, nullable=True)
    slew_rate = top.flag("slew_rate", required=False, default=True)
    qsf = tuple(top.texts("qsf", required=False))
    return calibration, slew_rate, qsf


def parse_family(raw: Any, label: str = "family") -> Family:
    """Lê um arquivo de família, conferindo cada campo.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str, optional
        O nome usado nas mensagens.

    Returns
    -------
    Family
        A família.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    top, problems = open_section(raw, label)
    name = top.text("family")
    quartus = top.text("quartus_family")
    unit = top.text("logic_unit", choices=LOGIC_UNITS)
    pll = _pll(top)
    ram = _block_ram(top)
    memory_ip = top.text("memory_ip")
    jtag = top.flag("virtual_jtag")
    flash = top.text("onchip_flash", nullable=True, choices=ONCHIP_FLASH_IPS)
    fmax = _fmax(top)
    options = _options(top)
    finish(top, problems)
    return Family(
        FamilyNames(present(name), present(quartus), present(unit)),
        present(pll),
        BlockRam(present(ram[0]), present(ram[1]), present(memory_ip)),
        FamilyFeatures(jtag, flash, options[1], options[2]),
        fmax,
        options[0],
    )
