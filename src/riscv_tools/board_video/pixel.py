"""O relógio de pixel que o topo gerado pede ao PLL."""

from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from riscv_tools.board_video.plan import VideoPlan
from riscv_tools.board_video.resolve import VideoError
from riscv_tools.memory_map.external import external_list
from riscv_tools.memory_map.kinds import (
    EXTERNAL,
    PIXEL_ENTITIES,
    SERIAL_ENTITIES,
)

_KHZ_PER_MHZ = 1000


@dataclass(frozen=True)
class PixelRequest:
    """Os relógios de vídeo que os periféricos de uma plataforma pedem.

    Parameters
    ----------
    mhz : Fraction
        O relógio de pixel.
    serial : bool
        Se um periférico também usa o relógio serial, cinco vezes o de
        pixel.
    """

    mhz: Fraction
    serial: bool = False


def _entities(platform: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """Lista as entidades da plataforma com as entradas delas.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    list of tuple
        A entidade e a entrada de cada periférico externo.
    """
    out: list[tuple[str, dict[str, Any]]] = []
    for item in external_list(platform):
        variant = EXTERNAL[str(item["kind"])].variant(item)
        if variant is not None:
            out.append((variant.entity, item))
    return out


def uses_pixel(platform: dict[str, Any]) -> bool:
    """Diz se um periférico da plataforma usa um relógio de pixel.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    bool
        Verdadeiro quando um periférico externo tem a porta do relógio
        de pixel.
    """
    return any(e in PIXEL_ENTITIES for e, _ in _entities(platform))


def _written_khz(users: list[dict[str, Any]]) -> int | None:
    """Lê o `pixel_clock_khz` que os periféricos escrevem.

    Parameters
    ----------
    users : list of dict of str to Any
        Os periféricos que usam um relógio de pixel.

    Returns
    -------
    int or None
        O valor escrito, ou None quando nenhum periférico escreve um.

    Raises
    ------
    VideoError
        Se dois periféricos escrevem valores diferentes.
    """
    written = {
        int(i["pixel_clock_khz"]) for i in users if "pixel_clock_khz" in i
    }
    if len(written) > 1:
        raise VideoError(
            "peripherals write different pixel_clock_khz values "
            f"({', '.join(str(v) for v in sorted(written))})"
        )
    return next(iter(written), None)


def pixel_request(
    platform: dict[str, Any], video: VideoPlan | None
) -> PixelRequest | None:
    """Diz que relógios de vídeo os periféricos da plataforma usam.

    O relógio de pixel é o do modo resolvido. Um periférico que escreve
    `pixel_clock_khz` pede o mesmo valor, e os dois precisam concordar.
    Sem modo resolvido, o valor escrito é a única fonte.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    video : VideoPlan or None
        O vídeo resolvido.

    Returns
    -------
    PixelRequest or None
        None quando nenhum periférico usa relógio de pixel ou quando
        nenhuma fonte dá a frequência dele.

    Raises
    ------
    VideoError
        Se um `pixel_clock_khz` difere do relógio do modo ou dois
        periféricos escrevem valores diferentes.
    """
    users = [
        item
        for entity, item in _entities(platform)
        if entity in PIXEL_ENTITIES
    ]
    if not users:
        return None
    serial = any(e in SERIAL_ENTITIES for e, _ in _entities(platform))
    written = _written_khz(users)
    mode = Fraction(str(video.mode.pixel_clock_mhz)) if video else None
    if written is not None:
        khz = Fraction(written, _KHZ_PER_MHZ)
        if mode is not None and khz != mode:
            raise VideoError(
                f"pixel_clock_khz {written} differs from the "
                f"{mode} MHz of mode {video.mode.name if video else ''}"
            )
        mode = khz
    return None if mode is None else PixelRequest(mode, serial)
