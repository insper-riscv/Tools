"""Lê um arquivo de chip de memória (`Memory/chips/<chip>.yaml`)."""

from typing import Any

from riscv_tools.board_schema.fields import (
    Section,
    finish,
    open_section,
    present,
)
from riscv_tools.board_schema.model import (
    Chip,
    ChipSectors,
    ChipShape,
    ChipTiming,
)

CHIP_KINDS = ("sdram", "sram", "nor", "serial_flash")
SOURCES = ("datasheet", "inferido")
SDRAM_FIELDS = ("banks", "row_bits", "col_bits")


def _numbers(parent: Section, key: str, required: bool) -> dict[str, float]:
    """Lê um mapeamento cujos valores são todos números.

    Parameters
    ----------
    parent : Section
        O chip.
    key : str
        O campo.
    required : bool
        Se a falta do campo é um problema.

    Returns
    -------
    dict of str to float
        Os valores; vazio quando o campo não existe.
    """
    section = parent.section(key, required=required)
    if section is None:
        return {}
    found: dict[str, float] = {}
    for name in section.names():
        value = section.number(name, minimum=0)
        if value is not None:
            found[name] = value
    section.done()
    return found


def _organization(parent: Section, kind: str | None) -> dict[str, int]:
    """Lê a seção `organization`.

    Parameters
    ----------
    parent : Section
        O chip.
    kind : str or None
        O tipo do chip, que decide os campos de que ele precisa.

    Returns
    -------
    dict of str to int
        Os campos da organização.
    """
    section = parent.section("organization")
    if section is None:
        return {}
    wanted = ["words", "width"]
    if kind == "sdram":
        wanted += list(SDRAM_FIELDS)
    elif kind is None:
        # Sem tipo válido o erro é o do tipo, não o dos campos.
        for name in SDRAM_FIELDS:
            section.get(name)
    found: dict[str, int] = {}
    for name in wanted:
        value = section.integer(name, minimum=1)
        if value is not None:
            found[name] = value
    section.done()
    return found


def _sectors(top: Section) -> tuple[int | None, int | None]:
    """Lê os tamanhos de setor de uma flash, o comum e o de boot."""
    sector = top.integer("sector_bytes", required=False, minimum=1)
    boot = top.integer("boot_sector_bytes", required=False, minimum=1)
    return sector, boot


def parse_chip(raw: Any, label: str = "chip") -> Chip:
    """Lê um arquivo de chip já mesclado pela cadeia de `extends`.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str, optional
        O nome usado nas mensagens.

    Returns
    -------
    Chip
        O chip.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    top, problems = open_section(raw, label)
    name = top.text("chip")
    kind = top.text("kind", choices=CHIP_KINDS)
    organization = _organization(top, kind)
    cas = top.integer("cas_latency", required=False, minimum=1)
    tck_cl2 = top.integer("tck_cl2_ps", required=False, minimum=1)
    timing = _numbers(top, "timing", True)
    io_timing = _numbers(top, "io_timing", False)
    max_mhz = top.number("max_mhz", required=False, minimum=0)
    sector, boot = _sectors(top)
    source = top.text("source", choices=SOURCES)
    finish(top, problems)
    return Chip(
        present(name),
        present(kind),
        ChipShape(organization["words"], organization["width"], organization),
        ChipTiming(timing, io_timing, max_mhz, cas, tck_cl2),
        ChipSectors(sector, boot),
        present(source),
    )
