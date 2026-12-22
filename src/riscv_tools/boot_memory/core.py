"""Gera o bootloader comum de um projeto (o seu boot_memory.S).

A memória de boot não tem fonte de teste nem par com o crt0, por isso é
gerada uma vez por execução, e não uma vez por teste, e o chamador
reaproveita a imagem.
"""

from dataclasses import dataclass
from pathlib import Path

from riscv_tools.bin_to_image.core import bin_to_hex
from riscv_tools.compiler.build import (
    C_STANDARD_FLAGS,
    elf_to_bin,
    elf_to_verilog_hex,
    run_gcc,
)
from riscv_tools.config_schema import ToolchainConfig
from riscv_tools.config_views import BootPaths


def boot_gcc_args(
    march: str,
    abi: str,
    linker: Path,
    source: Path,
    elf: Path,
    *extra: str,
) -> list[str]:
    """Lista os argumentos do gcc que geram a memória de boot.

    Parameters
    ----------
    march : str
        O `-march`, como `rv32i` ou `rv32e`.
    abi : str
        O `-mabi`, como `ilp32` ou `ilp32e`.
    linker : Path
        O linker script da memória de boot.
    source : Path
        O `boot_memory.S`.
    elf : Path
        O ELF a escrever.
    *extra : str
        Outras opções, colocadas antes do linker script.

    Returns
    -------
    list of str
        Os argumentos depois do binário do gcc.
    """
    return [
        f"-march={march}",
        f"-mabi={abi}",
        "-O0",
        *C_STANDARD_FLAGS,
        "-ffreestanding",
        "-nostdlib",
        "-nostartfiles",
        *extra,
        "-T",
        str(linker),
        str(source),
        "-o",
        str(elf),
    ]


@dataclass(frozen=True)
class BootMemoryOptions:
    """O que varia entre as gerações da memória de boot.

    Parameters
    ----------
    hex_format : str
        "words" para uma palavra de 32 bits por linha, "verilog" para o
        formato do `objcopy -O verilog` (ver
        compiler.elf_to_verilog_hex).
    base : str
        A letra da ISA base da plataforma, `i` para RV32I (`ilp32`) ou
        `e` para RV32E (`ilp32e`).
    """

    hex_format: str = "words"
    base: str = "i"


def build_boot_memory(
    toolchain: ToolchainConfig,
    paths: BootPaths,
    root: Path,
    build_dir: Path,
    options: BootMemoryOptions | None = None,
) -> Path:
    """Compila boot_memory.S/.ld num .bin plano e depois num .hex.

    Parameters
    ----------
    toolchain : ToolchainConfig
        A seção `toolchain:` da configuração do projeto, com `gcc` e
        `objcopy`.
    paths : BootPaths
        A seção `paths:` da configuração do projeto, com `boot_memory` e
        `boot_memory_linker_script`.
    root : Path
        O diretório raiz do projeto consumidor, a partir do qual as
        entradas de paths são resolvidas.
    build_dir : Path
        Diretório onde escrever boot_memory.elf/.bin/.hex (criado se não
        existir).
    options : BootMemoryOptions, optional
        O formato do hex e a ISA base. O padrão é uma palavra por linha
        e RV32I.

    Returns
    -------
    Path
        Caminho do boot_memory.hex compilado.
    """
    options = options or BootMemoryOptions()
    base = options.base
    boot_memory_src = root / paths.boot_memory
    linker = root / paths.boot_memory_linker_script

    build_dir.mkdir(parents=True, exist_ok=True)
    elf = build_dir / "boot_memory.elf"
    bin_ = build_dir / "boot_memory.bin"
    hex_ = build_dir / "boot_memory.hex"

    run_gcc(
        toolchain,
        boot_gcc_args(
            f"rv32{base}",
            "ilp32e" if base == "e" else "ilp32",
            linker,
            boot_memory_src,
            elf,
        ),
    )
    elf_to_bin(toolchain, elf, bin_)
    if options.hex_format == "verilog":
        elf_to_verilog_hex(toolchain, elf, hex_)
    else:
        bin_to_hex(bin_, hex_)
    return hex_
