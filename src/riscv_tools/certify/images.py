"""Escreve as imagens que a simulação e a placa carregam."""

from pathlib import Path

from riscv_tools import bin_to_image
from riscv_tools.certify.segments import load_segments, region_image

_ADDRESS_SPACE = 1 << 32


_NOP = 0x00000013


_LUI_OPCODE = 0x37


_JALR_OPCODE = 0x67


_LOW_12_BITS = 0xFFF


_HIGH_20_BITS = 0xFFFFF000


def write_images(
    elf: Path, out_dir: Path, name: str, data_base: int, boot_bytes: int
) -> dict[str, Path]:
    """Escreve de um ELF as três imagens hex que a simulação carrega.

    A região de código (abaixo de `data_base`) vai para a memória de
    instruções, e os primeiros `boot_bytes` bytes dela também para a
    memória de boot. A região de dados (a partir de `data_base`) vai para
    a memória de dados. Cada seção do ELF é carregada no endereço em que
    roda.

    Parameters
    ----------
    elf : Path
        O ELF do ACT4.
    out_dir : Path
        Onde os arquivos `.bin` e `.hex` são escritos.
    name : str
        Radical dos nomes de arquivo.
    data_base : int
        Primeiro endereço da memória de dados.
    boot_bytes : int
        Tamanho em bytes da memória de boot, no endereço 0.

    Returns
    -------
    dict of {str: Path}
        Os arquivos hex, sob as chaves `boot_hex_path`, `hex_path` e
        `data_hex_path`.
    """
    segments = load_segments(elf)
    code = region_image(segments, 0, data_base)
    data = region_image(segments, data_base, _ADDRESS_SPACE)
    images = {
        "boot_hex_path": code[:boot_bytes],
        "hex_path": code,
        "data_hex_path": data,
    }
    paths: dict[str, Path] = {}
    for key, image in images.items():
        suffix = (
            key.removesuffix("_hex_path") if key != "hex_path" else "instr"
        )
        bin_path = out_dir / f"{name}.{suffix}.bin"
        hex_path = out_dir / f"{name}.{suffix}.hex"
        # Ao menos uma palavra, para o arquivo nunca ficar vazio.
        bin_path.write_bytes(image or bytes(4))
        bin_to_image.bin_to_hex(bin_path, hex_path)
        paths[key] = hex_path
    return paths


def sdram_boot_words(sdram_base: int) -> list[int]:
    """Retorna a memória de boot que salta para a SDRAM.

    As palavras são um nop, `lui x1, base` e `jalr x0, 0(x1)`. O core não
    executa a primeira palavra após o reset, e a base tem os 12 bits
    baixos zerados (a SDRAM é alinhada em 64 MB).
    """
    if sdram_base & _LOW_12_BITS:
        raise ValueError(
            f"the SDRAM base {sdram_base:#x} is not 4 KiB aligned"
        )
    lui_x1 = (sdram_base & _HIGH_20_BITS) | (1 << 7) | _LUI_OPCODE
    jalr_x0 = (1 << 15) | _JALR_OPCODE
    return [_NOP, lui_x1, jalr_x0]


def write_sdram_images(
    elf: Path, out_dir: Path, name: str, sdram_base: int
) -> dict[str, Path]:
    """Escreve de um ELF as duas imagens hex da simulação com SDRAM.

    O ELF tem tudo na SDRAM, carregado no endereço em que roda. A imagem
    do chip de SDRAM começa em `sdram_base`, e a memória de instruções de
    boot só salta para lá.

    Parameters
    ----------
    elf : Path
        O ELF do ACT4.
    out_dir : Path
        Onde os arquivos são escritos.
    name : str
        Radical dos nomes de arquivo.
    sdram_base : int
        Primeiro endereço da SDRAM.

    Returns
    -------
    dict of {str: Path}
        Os arquivos hex, sob as chaves `boot_hex_path` e
        `sdram_hex_path`. `hex_path` é também a imagem de boot, para a
        flash que a plataforma ainda tem e ninguém lê.
    """
    segments = load_segments(elf)
    sdram = region_image(segments, sdram_base, _ADDRESS_SPACE)
    boot = b"".join(
        word.to_bytes(4, "little") for word in sdram_boot_words(sdram_base)
    )
    paths: dict[str, Path] = {}
    for key, suffix, image in (
        ("boot_hex_path", "boot", boot),
        ("sdram_hex_path", "sdram", sdram),
    ):
        bin_path = out_dir / f"{name}.{suffix}.bin"
        hex_path = out_dir / f"{name}.{suffix}.hex"
        bin_path.write_bytes(image or bytes(4))
        bin_to_image.bin_to_hex(bin_path, hex_path)
        paths[key] = hex_path
    paths["hex_path"] = paths["boot_hex_path"]
    return paths


def write_flash_images(
    elf: Path, out_dir: Path, name: str, flash_base: int, sdram_base: int
) -> dict[str, Path]:
    """Escreve de um ELF as três imagens hex da plataforma.

    O ELF tem o código na memória de instruções e os dados na SDRAM, cada
    um carregado no endereço em que roda. A imagem da memória de
    instruções começa em `flash_base`, a da SDRAM em `sdram_base`, e a
    memória de boot só salta para a memória de instruções.

    Parameters
    ----------
    elf : Path
        O ELF do ACT4.
    out_dir : Path
        Onde os arquivos são escritos.
    name : str
        Radical dos nomes de arquivo.
    flash_base : int
        Primeiro endereço da memória de instruções.
    sdram_base : int
        Primeiro endereço da SDRAM.

    Returns
    -------
    dict of {str: Path}
        Os arquivos hex, sob as chaves `boot_hex_path`, `hex_path` (a
        memória de instruções) e `sdram_hex_path`.
    """
    segments = load_segments(elf)
    flash = region_image(segments, flash_base, sdram_base)
    sdram = region_image(segments, sdram_base, _ADDRESS_SPACE)
    boot = b"".join(
        word.to_bytes(4, "little") for word in sdram_boot_words(flash_base)
    )
    paths: dict[str, Path] = {}
    for key, suffix, image in (
        ("boot_hex_path", "boot", boot),
        ("hex_path", "flash", flash),
        ("sdram_hex_path", "sdram", sdram),
    ):
        bin_path = out_dir / f"{name}.{suffix}.bin"
        hex_path = out_dir / f"{name}.{suffix}.hex"
        bin_path.write_bytes(image or bytes(4))
        bin_to_image.bin_to_hex(bin_path, hex_path)
        paths[key] = hex_path
    return paths
