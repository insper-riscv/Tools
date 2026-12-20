"""As macros que um projeto ASIC instancia, segundo sua plataforma.

A lista sai dos tamanhos do mapa de memória e das larguras dos pinos, e
não da netlist, para que a checagem possa comparar as duas.
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from riscv_tools.new_project.asic_design import AsicDesign

Value = int | str
Key = tuple[str, tuple[tuple[str, Value], ...]]
_CONSTANT = re.compile(
    r"constant\s+(\w+)\s*:\s*(?:positive|natural)\s*:=\s*(\d+)\s*;"
)
# Os nomes de conteúdo que a boot_memory e a flash do Memory passam.
BOOT_CONTENT = "./boot_memory_init.mif"
FLASH_CONTENT = "./init.mif"


@dataclass(frozen=True)
class Macro:
    """Um tipo de macro de um projeto.

    Parameters
    ----------
    name : str
        A célula.
    generics : tuple of tuple of (str, int or str)
        Seus generics, ordenados pelo nome.
    instances : int
        Quantas delas o projeto tem.
    """

    name: str
    generics: tuple[tuple[str, Value], ...]
    instances: int

    def as_json(self) -> dict[str, object]:
        """Escreve a macro como o manifesto a escreve."""
        return {
            "name": self.name,
            "generics": dict(self.generics),
            "instances": self.instances,
        }


def grouped(found: Iterable[Key]) -> tuple[Macro, ...]:
    """Conta as macros iguais, ordenadas por nome e generics."""
    counted = Counter(found)
    return tuple(
        Macro(name, generics, counted[name, generics])
        for name, generics in sorted(counted, key=repr)
    )


def key(name: str, **generics: Value) -> Key:
    """Identifica uma macro pela célula e pelos generics."""
    return name, tuple(sorted(generics.items()))


def _sizes(package: str) -> dict[str, int]:
    """Lê do pacote do mapa os tamanhos das memórias."""
    found = {name: int(value) for name, value in _CONSTANT.findall(package)}
    wanted = (
        "BOOT_MEMORY_SIZE_BYTES",
        "INSTR_STORAGE_BYTES",
        "DATA_STORAGE_BYTES",
    )
    missing = [name for name in wanted if name not in found]
    if missing:
        raise ValueError(f"the map package lacks {', '.join(missing)}")
    return found


def _rom(size_bytes: int, content: str) -> Key:
    """Identifica uma ROM de instruções com palavras de 32 bits."""
    words = size_bytes // 4
    return key(
        "rom_1r",
        word_count=words,
        addr_bits=(words - 1).bit_length(),
        data_width=32,
        init_file=content,
    )


def declared_macros(design: AsicDesign, package: str) -> tuple[Macro, ...]:
    """Lista as macros que um projeto deve manter como caixas-pretas.

    Parameters
    ----------
    design : AsicDesign
        O projeto.
    package : str
        O texto do pacote do mapa de memória.

    Returns
    -------
    tuple of Macro
        A memória de instruções BOOT_MEMORY, as duas portas de leitura
        da memória de instruções, a SRAM dos dados e os bancos de
        células de E/S.
    """
    sizes = _sizes(package)
    flash = _rom(sizes["INSTR_STORAGE_BYTES"], FLASH_CONTENT)
    words = sizes["DATA_STORAGE_BYTES"] // 4
    found = [
        _rom(sizes["BOOT_MEMORY_SIZE_BYTES"], BOOT_CONTENT),
        flash,
        flash,
        key(
            "sram_1rw",
            word_count=words,
            addr_bits=(words - 1).bit_length(),
            data_width=32,
            byte_lanes=4,
        ),
    ]
    pins = design.top.pins
    found += [
        key("io_pad_bidir", width=width)
        for width in (pins.switches, pins.keys)
        if width
    ]
    return grouped(found)
