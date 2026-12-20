"""O que as regras comparam, a plataforma, uma placa e o catálogo."""

from dataclasses import dataclass, field
from typing import Any, ClassVar

from riscv_tools.board_schema import (
    Board,
    Chip,
    Family,
    Pin,
    PlatformBoardFields,
    VideoMode,
)
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_schema.platform_fields import MemoryUse
from riscv_tools.fit_estimate.table import CalibrationTable
from riscv_tools.memory_map.core import platform_list
from riscv_tools.memory_map.expressions import evaluate
from riscv_tools.memory_map.parts import Part, data_parts, parts

# A chave de `memories` do board.yaml para cada dispositivo do platform.
BOARD_KEY = {
    "sdram": "sdram",
    "sram": "sram",
    "nor": "nor",
    "flash-interna": "onchip_flash",
    "serial": "serial_flash",
}
DEVICE_OF = {key: device for device, key in BOARD_KEY.items()}
DEVICE_LABEL = {
    "sdram": "SDRAM",
    "sram": "SRAM",
    "nor": "NOR",
    "flash-interna": "internal FLASH",
    "serial": "serial FLASH",
}


@dataclass(frozen=True)
class Region:
    """Uma região atrás da porta externa do core.

    Parameters
    ----------
    name : str
        O nome da região.
    base : int
        O primeiro endereço.
    size : int
        Os bytes.
    memory : str
        `instr` ou `data`, com o índice quando há várias memórias no
        lado (`instr1`).
    """

    name: str
    base: int
    size: int
    memory: str


@dataclass(frozen=True)
class BoardCatalog:
    """O que o catálogo diz da placa em que a plataforma é conferida.

    Parameters
    ----------
    family : Family
        A família da placa.
    chips : dict of str to Chip
        Os chips que a placa carrega, por nome.
    pins : list of Pin or None
        Os sinais da placa, None quando o arquivo não foi lido.
    calibrated : bool
        Se o arquivo de calibração da família existe.
    table : CalibrationTable or None
        A tabela de calibração da família, None sem o arquivo.
    video_modes : dict of str to VideoMode
        O catálogo de modos de vídeo, lido quando a plataforma pede
        vídeo.
    """

    family: Family
    chips: dict[str, Chip]
    pins: list[Pin] | None = None
    calibrated: bool = False
    table: CalibrationTable | None = None
    video_modes: dict[str, VideoMode] = field(
        default_factory=dict[str, VideoMode]
    )


@dataclass(frozen=True)
class Context:
    """Uma plataforma contra uma placa.

    Todo campo de `catalog` também é um atributo só de leitura do
    contexto (`ctx.family` lê `ctx.catalog.family`).

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada, para o mapa.
    fields : PlatformBoardFields
        Os campos de placa da plataforma.
    board : Board
        A placa.
    catalog : BoardCatalog
        A família, os chips, os pinos, a calibração e os modos de vídeo
        da placa.
    needs : tuple of str
        Os tipos de recurso de placa que o fecho do topo pede.
    accept_inferred_pins : bool
        Se um pino apenas inferido pode ser usado.
    regions : list of Region
        As regiões atrás das memórias externas.
    """

    platform: dict[str, Any]
    fields: PlatformBoardFields
    board: Board
    catalog: BoardCatalog
    needs: tuple[str, ...] = ()
    accept_inferred_pins: bool = False
    regions: list[Region] = field(default_factory=list[Region])

    family: ClassVar[Delegate[Family]] = Delegate("catalog")
    chips: ClassVar[Delegate[dict[str, Chip]]] = Delegate("catalog")
    pins: ClassVar[Delegate[list[Pin] | None]] = Delegate("catalog")
    calibrated: ClassVar[Delegate[bool]] = Delegate("catalog")
    table: ClassVar[Delegate[CalibrationTable | None]] = Delegate("catalog")
    video_modes: ClassVar[Delegate[dict[str, VideoMode]]] = Delegate("catalog")

    def used_devices(self) -> dict[str, MemoryUse]:
        """Lista as memórias que a plataforma faz com um dispositivo.

        Returns
        -------
        dict of str to MemoryUse
            As memórias (`instr`, `data` e, se houver, `instr1` etc.)
            cujo backend é `dispositivo`.
        """
        return {
            key: use
            for key, use in self.fields.memories.items()
            if use.backend == "dispositivo" and use.device is not None
        }

    def chip_of(self, device: str) -> Chip | None:
        """Acha o chip de um tipo de dispositivo na placa.

        Parameters
        ----------
        device : str
            Um dispositivo do vocabulário da plataforma.

        Returns
        -------
        Chip or None
            O chip, ou None quando a placa não tem a memória ou ela não
            está no catálogo.
        """
        memory = self.board.memories.get(BOARD_KEY[device])
        return None if memory is None else self.chips.get(memory.chip or "")

    def capacity(self, device: str) -> int | None:
        """Dá os bytes que a placa tem de um tipo de dispositivo.

        Parameters
        ----------
        device : str
            Um dispositivo do vocabulário da plataforma.

        Returns
        -------
        int or None
            Os bytes, ou None quando a placa não tem o dispositivo ou o
            tamanho é desconhecido.
        """
        memory = self.board.memories.get(BOARD_KEY[device])
        if memory is None:
            return None
        if memory.bytes is not None:
            return memory.bytes
        chip = self.chip_of(device)
        return None if chip is None else chip.capacity_bytes * memory.chips


def _split(
    found: list[Region], memory: str, name: str, listed: list[Part]
) -> list[Region]:
    """Põe as memórias de um lado no lugar do envelope dele."""
    if not listed:
        return [r for r in found if r.memory == memory]
    return [
        Region(
            f"{name}{part.index or ''}",
            part.base,
            part.size,
            f"{memory}{part.index or ''}",
        )
        for part in listed
    ]


def external_regions(platform: dict[str, Any]) -> list[Region]:
    """Lista as regiões atrás das memórias externas.

    A primeira região de uma plataforma é a memória de boot, sempre
    dentro do core, e as outras são a memória de instruções ou a de
    dados conforme o `kind`.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    list of Region
        As regiões depois da memória de boot. Com várias memórias num
        lado, uma por memória no lugar do envelope delas: `INSTR` de
        `instr`, depois `INSTR1` de `instr1` e assim por diante, e
        `DATA` de `data`, depois `DATA1` de `data1`.
    """
    found = [
        Region(
            str(item["name"]),
            evaluate(item["base"]),
            evaluate(item["size"]),
            "data" if item.get("kind") == "ram" else "instr",
        )
        for item in platform_list(platform, "regions")[1:]
    ]
    return _split(found, "instr", "INSTR", parts(platform)) + _split(
        found, "data", "DATA", data_parts(platform)
    )
