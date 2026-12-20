"""Lê o vídeo de uma placa e o catálogo de modos de vídeo.

A placa declara o que sua saída oferece (`io.video` do `board.yaml`), e
a temporização de cada modo fica uma só vez no catálogo
`boards/video-modes.yaml`, de modo que duas placas que aceitam
`640x480@60` leem os mesmos totais, sincronismos e polaridades.
"""

import re
from typing import Any

from riscv_tools.board_schema.fields import Section, raise_if
from riscv_tools.board_schema.model import VideoAxis, VideoMode, VideoRole

VIDEO_KINDS = ("vga", "hdmi")
CHANNEL_BITS = (4, 8)
POLARITIES = ("negative", "positive")
ASPECTS = ("4:3", "16:9")
MODE_NAME = re.compile(r"^(\d+)x(\d+)@(\d+)$")
# O YAML 1.1 lê `4:3` e `16:9` sem aspas como números sexagesimais.
_SEXAGESIMAL = {4 * 60 + 3: "4:3", 16 * 60 + 9: "16:9"}


def read_aspect(entry: Section, key: str) -> str | None:
    """Lê uma proporção, aceitando a forma que o YAML torna número.

    Parameters
    ----------
    entry : Section
        A seção que tem o campo.
    key : str
        O campo.

    Returns
    -------
    str or None
        `4:3` ou `16:9`; None quando o campo falta ou é inválido.
    """
    value = entry.get(key)
    if value is None:
        return None
    if isinstance(value, int) and not isinstance(value, bool):
        value = _SEXAGESIMAL.get(value, value)
    if value not in ASPECTS:
        entry.fail(key, f"must be one of {', '.join(ASPECTS)}")
        return None
    return str(value)


def parse_video_role(entry: Section) -> VideoRole | None:
    """Lê a seção `io.video` de uma placa.

    Parameters
    ----------
    entry : Section
        A seção `io.video`.

    Returns
    -------
    VideoRole or None
        O papel; None quando um campo é inválido.
    """
    kind = entry.text("kind", choices=VIDEO_KINDS)
    bits = entry.integer("channel_bits")
    signals = entry.text("signals")
    default = entry.text("default_mode")
    modes = tuple(entry.texts("modes"))
    entry.done()
    if bits is not None and bits not in CHANNEL_BITS:
        entry.fail("channel_bits", "must be 4 or 8")
        bits = None
    for name in modes:
        if not MODE_NAME.match(name):
            entry.fail("modes", f"{name!r} is not <width>x<height>@<hertz>")
    if default is not None and default not in modes:
        entry.fail("default_mode", f"{default} is not in modes")
    if None in (kind, bits, signals, default) or not modes:
        return None
    return VideoRole(
        str(kind), int(bits or 0), str(signals), str(default), modes
    )


def _axis(parent: Section, key: str) -> VideoAxis | None:
    """Lê a temporização de um eixo de um modo.

    Parameters
    ----------
    parent : Section
        O modo.
    key : str
        `horizontal` ou `vertical`.

    Returns
    -------
    VideoAxis or None
        O eixo; None quando é inválido.
    """
    entry = parent.section(key)
    if entry is None:
        return None
    visible = entry.integer("visible", minimum=1)
    front = entry.integer("front_porch", minimum=0)
    sync = entry.integer("sync", minimum=1)
    back = entry.integer("back_porch", minimum=0)
    total = entry.integer("total", minimum=1)
    polarity = entry.text("polarity", choices=POLARITIES)
    entry.done()
    values = (visible, front, sync, back, total)
    if None in values or polarity is None:
        return None
    vis, fp, sy, bp, tot = (int(v or 0) for v in values)
    if vis + fp + sy + bp != tot:
        entry.fail(
            "total",
            f"is {tot} but visible + front_porch + sync + back_porch "
            f"is {vis + fp + sy + bp}",
        )
        return None
    return VideoAxis(vis, fp, sy, bp, tot, polarity == "positive")


def _mode(name: str, entry: Section) -> VideoMode | None:
    """Lê um modo do catálogo.

    Parameters
    ----------
    name : str
        O nome do modo.
    entry : Section
        A seção dele.

    Returns
    -------
    VideoMode or None
        O modo; None quando é inválido.
    """
    clock = entry.number("pixel_clock_mhz", minimum=0)
    horizontal = _axis(entry, "horizontal")
    vertical = _axis(entry, "vertical")
    entry.text("source", required=False)
    entry.done()
    found = MODE_NAME.match(name)
    if found is None:
        entry.problems.append(
            f"{entry.label}: the name must be <width>x<height>@<hertz>"
        )
        return None
    if clock is None or horizontal is None or vertical is None:
        return None
    size = (int(found.group(1)), int(found.group(2)))
    if size != (horizontal.visible, vertical.visible):
        entry.problems.append(
            f"{entry.label}: the name says {size[0]}x{size[1]} but "
            f"the visible area is {horizontal.visible}x{vertical.visible}"
        )
        return None
    return VideoMode(name, clock, horizontal, vertical)


def parse_video_modes(
    raw: Any, label: str = "video-modes"
) -> dict[str, VideoMode]:
    """Lê o catálogo de modos de vídeo.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str, optional
        O nome usado nas mensagens.

    Returns
    -------
    dict of str to VideoMode
        Os modos pelo nome, na ordem do arquivo.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    problems: list[str] = []
    top = Section(label, raw, problems)
    section = top.section("modes")
    found: dict[str, VideoMode] = {}
    if section is not None:
        for name in section.names():
            entry = section.section(name)
            mode = None if entry is None else _mode(name, entry)
            if mode is not None:
                found[name] = mode
    top.done()
    raise_if(problems)
    return found
