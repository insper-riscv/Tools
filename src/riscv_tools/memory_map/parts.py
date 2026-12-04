"""As várias memórias de instrução de uma plataforma lida.

Quem trata um lado como uma só memória usa as regiões e a seção
`memory`, que vêm do primeiro segmento e do envelope. Quem precisa de
cada memória (o topo, a placa, o cabimento e as imagens) pergunta aqui.
Com um segmento só a lista é vazia, e o caminho de uma memória fica o
mesmo.
"""

from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.segments import SEGMENTS_KEY

# Menos memórias que isto é o caminho de uma só.
_SEVERAL = 2
# O dispositivo da placa de cada tipo que é um chip.
_DEVICE = {"flash": "nor", "sdram": "sdram"}


@dataclass(frozen=True)
class Part:
    """Uma das memórias de instrução.

    Parameters
    ----------
    index : int
        A posição na lista; a 0 é a do boot, dos bancos e da cache.
    kind : str
        `emulated`, `flash` ou `sdram`.
    base : int
        O primeiro endereço de byte no mapa.
    size : int
        Os bytes.
    latency : dict of {str: Any}
        `first` e `next` da memória emulada; vazio sem eles.
    offset : int or str or None
        O byte do chip onde o segmento começa (`sdram`), como escrito.
    storage : str, optional
        `block` ou `lut`, onde o FPGA guarda a memória emulada.
    """

    index: int
    kind: str
    base: int
    size: int
    latency: dict[str, Any]
    offset: int | str | None = None
    storage: str = "block"

    @property
    def end(self) -> int:
        """Dá o primeiro endereço depois da memória.

        Returns
        -------
        int
            `base + size`.
        """
        return self.base + self.size

    @property
    def device(self) -> str | None:
        """Dá o chip da placa que a memória é.

        Returns
        -------
        str or None
            `nor` ou `sdram`; None na memória emulada.
        """
        return _DEVICE.get(self.kind)

    @property
    def storage_bytes(self) -> int:
        """Dá os bytes de bloco da FPGA de uma memória emulada.

        A primeira memória é endereçada pelo endereço do mapa, como a
        FLASH única, e as demais pelo deslocamento dentro delas.

        Returns
        -------
        int
            A menor potência de dois que cobre o que se endereça.
        """
        needed = self.size if self.index else self.end
        return 1 << (needed - 1).bit_length()


def parts(platform: dict[str, Any]) -> list[Part]:
    """Lista as memórias de instrução quando há mais de uma.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of Part
        As memórias, na ordem dos endereços; vazia com uma só.
    """
    sides = cast("dict[str, Any]", platform.get(SEGMENTS_KEY) or {})
    listed = cast("list[dict[str, Any]]", sides.get("instructions") or [])
    if len(listed) < _SEVERAL:
        return []
    return [
        Part(
            index,
            str(seg["type"]),
            evaluate(seg["base"]),
            evaluate(seg["size"]),
            cast("dict[str, Any]", seg.get("latency") or {}),
            seg.get("offset"),
            str(seg.get("storage", "block")),
        )
        for index, seg in enumerate(listed)
    ]


def part_devices(platform: dict[str, Any]) -> list[str]:
    """Lista os chips das memórias de instrução depois da primeira.

    A primeira é a de `memory.rom`, que quem pergunta já lê.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    list of str
        `nor` e `sdram`, na ordem das memórias.
    """
    return [part.device for part in parts(platform)[1:] if part.device]


def sdram_part(platform: dict[str, Any]) -> Part | None:
    """Acha a memória de instruções na SDRAM entre várias.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida.

    Returns
    -------
    Part or None
        A memória; None com um segmento só ou sem nenhuma na SDRAM.
    """
    return next((p for p in parts(platform) if p.kind == "sdram"), None)
