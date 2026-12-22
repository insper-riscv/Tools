"""Diz quem usa a SRAM de uma plataforma e confere a divisão dela.

Toda SRAM entra pelo subsistema com o carregador, guarde ela
instruções, dados ou os dois, sozinha ou entre várias memórias: o
hospedeiro a alcança sempre. Os dois lados podem dividir o chip, cada
um com o seu `offset`, o byte do chip onde o segmento começa.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.memory_map.core import Mismatch, platform_dict, platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.layout import DATA, INSTR
from riscv_tools.memory_map.parts import Part, data_parts, parts

PAGE = 4096
_REGION = {"instr": INSTR, "data": DATA}


@dataclass(frozen=True)
class SramUse:
    """Onde um lado fica na SRAM.

    Parameters
    ----------
    key : str
        `instr` (instruções) ou `data` (dados).
    base : int
        O primeiro endereço de byte do segmento no SoC.
    size : int
        Os bytes.
    offset : int
        O byte do chip onde o segmento começa.
    given : bool
        A plataforma escreveu o `offset`.
    index : int
        A posição do segmento no lado.
    """

    key: str
    base: int
    size: int
    offset: int
    given: bool
    index: int = 0

    @property
    def end(self) -> int:
        """Dá o primeiro byte do chip depois do segmento.

        Returns
        -------
        int
            `offset + size`.
        """
        return self.offset + self.size


def _use(key: str, base: int, size: int, raw: Any, index: int = 0) -> SramUse:
    """Monta um uso a partir do `offset` como escrito."""
    offset = 0 if raw is None else evaluate(raw)
    return SramUse(key, base, size, offset, raw is not None, index)


def _single(platform: dict[str, Any], key: str) -> SramUse | None:
    """Acha a SRAM que é a única memória de um lado."""
    entry = platform_dict(platform, "memory").get(key)
    if not isinstance(entry, dict):
        return None
    if cast("dict[str, Any]", entry).get("device") != "sram":
        return None
    for region in platform_list(platform, "regions"):
        if region["name"] == _REGION[key]:
            base, size = evaluate(region["base"]), evaluate(region["size"])
            return _use(key, base, size, region.get("offset"))
    return None


def _segment(platform: dict[str, Any], key: str) -> SramUse | None:
    """Acha o segmento da SRAM de um lado, de uma ou de várias."""
    if not isinstance(platform.get("memory", {}), dict):
        return None
    listed: list[Part] = (parts if key == "instr" else data_parts)(platform)
    if not listed:
        return _single(platform, key)
    part = next((p for p in listed if p.kind == "sram"), None)
    if part is None:
        return None
    return _use(key, part.base, part.size, part.offset, part.index)


def uses(platform: dict[str, Any]) -> dict[str, SramUse]:
    """Lista os lados que entram no subsistema da SRAM.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    dict of {str: SramUse}
        Por `instr` e `data`; vazio quando a SRAM não é usada.
    """
    found = (_segment(platform, "instr"), _segment(platform, "data"))
    return {use.key: use for use in found if use is not None}


def _shared(found: dict[str, SramUse]) -> list[str]:
    """Confere os dois lados no mesmo chip."""
    if len(found) < len(_REGION):
        return []
    if not all(use.given for use in found.values()):
        return [
            "the instruction memory and the data memory share the sram "
            "chip, so each needs an offset"
        ]
    first, second = sorted(found.values(), key=lambda use: use.offset)
    if first.end > second.offset:
        return [
            f"the sram ranges [{first.offset:#x}, {first.end:#x}) and "
            f"[{second.offset:#x}, {second.end:#x}) overlap in the chip"
        ]
    return []


def problems(platform: dict[str, Any]) -> list[Mismatch]:
    """Confere o uso da SRAM de uma plataforma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Mismatch
        Um `offset` fora de página, a falta dele no chip dividido ou a
        sobreposição nele.
    """
    # Um `memory` que não é mapeamento é recusado em outro módulo.
    if not isinstance(platform.get("memory", {}), dict):
        return []
    found = uses(platform)
    details = _shared(found)
    details += [
        f"the sram offset ({use.offset:#x}) and the size ({use.size:#x}) "
        f"must be multiples of {PAGE} bytes"
        for use in found.values()
        if _paged(platform, use)
        and (use.offset % PAGE or use.size % PAGE or use.offset < 0)
    ]
    return [Mismatch("memory", "", detail) for detail in details]


def _paged(platform: dict[str, Any], use: SramUse) -> bool:
    """Diz se o lado precisa ficar em páginas do chip.

    A SRAM que é a única memória de dados, sem `offset`, ocupa o chip a
    partir do começo e aceita qualquer tamanho.
    """
    return use.given or use.key == "instr" or bool(data_parts(platform))
