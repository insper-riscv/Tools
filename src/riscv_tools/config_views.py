"""As chaves que cada comando exige de uma seção do `config.yaml`.

Cada dataclass lista só o que um uso lê. Uma chave sem padrão é
exigida, e `config_schema.view` nomeia a que falta.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class DataMemory:
    """O tamanho e a base da memória de dados."""

    data_base: int
    data_words: int


@dataclass(frozen=True)
class DataLayoutKeys:
    """A base da memória de dados, o tamanho e o `tohost`."""

    data_base: int
    data_words: int
    tohost_addr: int


@dataclass(frozen=True)
class InstrMemory:
    """A base, o tamanho e a origem da memória de instruções."""

    instr_base: int
    instr_words: int
    instr_origin: int | None = None


@dataclass(frozen=True)
class BootWords:
    """O tamanho da memória de boot, em palavras."""

    boot_memory_words: int


@dataclass(frozen=True)
class BuildDir:
    """A pasta de saída da compilação."""

    build_dir: str


@dataclass(frozen=True)
class IncludeDir:
    """A pasta dos cabeçalhos do teste."""

    include_dir: str


@dataclass(frozen=True)
class SourceDirs:
    """As pastas dos testes em C e em assembly."""

    c_dir: str
    asm_dir: str


@dataclass(frozen=True)
class NorProgrammer:
    """A pasta das fontes do programador da NOR."""

    nor_programmer: str | None = None


@dataclass(frozen=True)
class SramCode:
    """A janela da SRAM que guarda as instruções."""

    sram_code: dict[str, Any]
    instr_origin: int | None = None
    instr_base: int | None = None


@dataclass(frozen=True)
class HostMemory:
    """A base da memória de dados e os endereços do `tohost`."""

    data_base: int
    tohost_addr: int
    fromhost_addr: int | None = None


@dataclass(frozen=True)
class NorBuild:
    """O que o programador da NOR pede de `paths` e de `toolchain`."""

    nor_programmer: str
    include_dir: str
    sources: list[str]


@dataclass(frozen=True)
class SpecsAndNm:
    """O arquivo specs e o `nm` da toolchain."""

    specs: str
    nm: str = "riscv32-unknown-elf-nm"


@dataclass(frozen=True)
class SpikeMemory:
    """As memórias que o Spike precisa mapear."""

    instr_words: int
    data_base: int
    data_words: int
    instr_origin: int | None = None
    instr_base: int | None = None


@dataclass(frozen=True)
class SpikeTools:
    """Os programas e símbolos do Spike."""

    spike_bin: str = "spike"
    tohost_symbol: str = "tohost"
    entry_symbol: str = "_start"
    timeout_s: int | float = 60


@dataclass(frozen=True)
class EmulatorKeys:
    """As fontes e as flags extras do programa de referência."""

    sources: list[str] = field(default_factory=list[str])
    gcc_flags: list[str] = field(default_factory=list[str])


@dataclass(frozen=True)
class BootSource:
    """O fonte da memória de boot, quando o projeto tem uma."""

    boot_memory: str | None = None


@dataclass(frozen=True)
class OptionalBuildDir:
    """A pasta de saída, com `build` quando o arquivo não a escreve."""

    build_dir: str | None = None


@dataclass(frozen=True)
class InstrOrigin:
    """Onde a memória de instruções começa no mapa do SoC."""

    instr_origin: int | None = None


@dataclass(frozen=True)
class DataBase:
    """A base da memória de dados."""

    data_base: int


@dataclass(frozen=True)
class InstrBase:
    """A base e a origem da memória de instruções."""

    instr_base: int
    instr_origin: int | None = None


@dataclass(frozen=True)
class BootPaths:
    """Os arquivos da memória de boot."""

    boot_memory: str
    boot_memory_linker_script: str
