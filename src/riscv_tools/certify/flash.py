"""Monta o stub de instruções e a imagem da SDRAM da placa."""

from pathlib import Path
from typing import Any

from riscv_tools import (
    bin_to_image,
    flash_image,
    rom_writer,
)
from riscv_tools.certify.segments import load_segments, region_image
from riscv_tools.certify.symbols import elf_symbol
from riscv_tools.config_schema import view
from riscv_tools.config_views import InstrMemory
from riscv_tools.jtag import JtagLink

_FENCE_I = 0x0000100F


_JR_T0 = 0x00028067


_LUI_OPCODE = 0x37


_LOW_12_BITS = 0xFFF


_HIGH_20_BITS = 0xFFFFF000


# Bytes da palavra HTIF tohost, que a imagem deixa zerados.
_TOHOST_BYTES = 8


_ADDRESS_SPACE = 1 << 32


class ElfDoesNotFitError(ValueError):
    """Um ELF não cabe onde a placa o carregaria."""


def flash_stub_words(sdram_base: int) -> list[int]:
    """Retorna o stub que manda o core para o ELF na SDRAM.

    Parameters
    ----------
    sdram_base : int
        Primeiro endereço da SDRAM, alinhado em 4 KiB.

    Returns
    -------
    list of int
        `fence.i`, `lui t0, base` e `jr t0`.
    """
    if sdram_base & _LOW_12_BITS:
        raise ValueError(
            f"the SDRAM base {sdram_base:#x} is not 4 KiB aligned"
        )
    lui_t0 = (sdram_base & _HIGH_20_BITS) | (5 << 7) | _LUI_OPCODE
    return [_FENCE_I, lui_t0, _JR_T0]


def image_words(
    elf: Path, sdram_base: int, region_words: int | None = None
) -> list[int]:
    """Retorna as palavras da imagem do ELF que começa na base da SDRAM.

    Parameters
    ----------
    elf : Path
        O ELF do ACT4 do alvo com SDRAM.
    sdram_base : int
        Primeiro endereço da SDRAM.
    region_words : int, optional
        Palavras da SDRAM que o ELF pode usar. Sem limite se omitido.

    Returns
    -------
    list of int
        As palavras de 32 bits de `sdram_base` até o último byte do ELF,
        little-endian, completadas com zeros até uma palavra inteira,
        com os 8 bytes de `tohost` zerados.

    Raises
    ------
    ElfDoesNotFitError
        Um segmento termina depois da região ou o `tohost` está fora
        dela.
    """
    tohost = elf_symbol(elf, "tohost")
    segments = load_segments(elf)
    if region_words is not None:
        _check_region(segments, tohost, sdram_base, region_words * 4)
    # O conteúdo de tohost no ELF contaria como o resultado dele.
    image = region_image(
        _without(segments, tohost, tohost + _TOHOST_BYTES),
        sdram_base,
        _ADDRESS_SPACE,
    )
    image += bytes(-len(image) % 4)
    return [
        int.from_bytes(image[i : i + 4], "little")
        for i in range(0, len(image), 4)
    ]


def _check_region(
    segments: list[tuple[int, bytes]], tohost: int, base: int, size: int
) -> None:
    """Recusa um ELF que a região de `size` bytes não comporta."""
    end = base + size
    last = max((addr + len(data) for addr, data in segments), default=base)
    if last > end:
        raise ElfDoesNotFitError(
            f"the ELF ends at {last:#x}, the SDRAM region at {end:#x} "
            "(act.sdram_region_bytes)"
        )
    if not base <= tohost <= end - 4:
        raise ElfDoesNotFitError(
            f"tohost {tohost:#x} is outside the SDRAM region "
            f"{base:#x} to {end:#x} (act.sdram_region_bytes)"
        )


def _without(
    segments: list[tuple[int, bytes]], start: int, end: int
) -> list[tuple[int, bytes]]:
    """Retira os bytes de `[start, end)` dos segmentos."""
    kept: list[tuple[int, bytes]] = []
    for address, contents in segments:
        head = contents[: max(start - address, 0)]
        tail = contents[max(end - address, 0) :]
        if head:
            kept.append((address, head))
        if tail:
            kept.append((max(address, end), tail))
    return kept


def write_flash_stub(
    link: JtagLink,
    cfg: dict[str, Any],
    build_dir: Path,
    sdram_base: int,
    root: Path | None = None,
) -> bool:
    """Escreve o stub na memória de instruções pelo JTAG.

    A memória de instruções é escrita como `quartus.instr_write_method`
    manda, pelo editor de memória ou pelo carregador da JTAG da memória
    de instruções.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, com memory.instr_base,
        memory.instr_words e quartus.instr_mem_instances.
    build_dir : Path
        Para onde vão os arquivos temporários de imagem.
    sdram_base : int
        Primeiro endereço da SDRAM.
    root : Path, optional
        A raiz do projeto, onde "nor_program" acha o programador. O
        diretório atual se omitido.

    Returns
    -------
    bool
        Verdadeiro quando a escrita reiniciou o core sozinha (o
        carregador da JTAG), e o chamador não deve pulsar `fromhost`.
    """
    stub = b"".join(
        w.to_bytes(4, "little") for w in flash_stub_words(sdram_base)
    )
    bin_path = build_dir / "flash_stub.bin"
    mif_path = build_dir / "flash_stub.mif"
    bin_path.write_bytes(stub)
    # O barramento de instruções endereça a memória cru, então o stub
    # fica no índice de palavra de memory.instr_base, para onde a
    # memória de boot salta (o mesmo enchimento que o `compile` dá a uma
    # imagem).
    instr = view(cfg, "memory", InstrMemory)
    origin = int(instr.instr_origin or 0)
    pad_words = (int(instr.instr_base) - origin) // 4
    bin_to_image.bin_to_mif(
        bin_path,
        mif_path,
        depth=pad_words + int(instr.instr_words),
        pad_words=pad_words,
    )
    return rom_writer.write_rom_configured(link, cfg, mif_path, root)


_HEADER_SIZE = flash_image.HEADER_SIZE


_JALR_X0_T0 = 0x00028067


def bank_stub_words(entry: int) -> list[int]:
    """Retorna o payload do banco que manda o core para um ELF.

    Parameters
    ----------
    entry : int
        Endereço da primeira instrução do ELF.

    Returns
    -------
    list of int
        `lui t0, hi(entry)` e `jalr x0, lo(entry)(t0)`, com o vai-um do
        sinal dos 12 bits baixos na parte alta.
    """
    high = (entry + 0x800) & _HIGH_20_BITS
    low = entry - high
    lui_t0 = high | (5 << 7) | _LUI_OPCODE
    jalr = _JALR_X0_T0 | ((low & _LOW_12_BITS) << 20)
    return [lui_t0, jalr]


def bank_image(
    cfg: dict[str, Any], code: bytes, entry: int, bank: str | None = None
) -> tuple[bytes, int]:
    """Embrulha o código de um ELF num banco de instruções válido.

    A memória de boot de uma plataforma com `instr_banks.banks` só salta
    para um banco cuja página de cabeçalho é válida. Aqui o banco leva
    um payload de duas instruções que salta para `entry`, e o código do
    ELF vem em `entry`, fora do payload que o cabeçalho soma, de modo
    que o ELF pode usar a memória de instruções inteira e não só um
    banco.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto, da qual usa
        `instr_banks.banks`.
    code : bytes
        O código do ELF como fica a partir de `entry`.
    entry : int
        Endereço do primeiro byte de `code`, depois da página de
        cabeçalho e do payload do banco.
    bank : str, optional
        Nome do banco. O primeiro se omitido.

    Returns
    -------
    tuple of (bytes, int)
        A imagem e o endereço do primeiro byte dela.

    Raises
    ------
    ValueError
        A plataforma não tem banco, o banco é desconhecido ou `entry`
        cai dentro da página de cabeçalho ou do payload.
    """
    flash_cfg: dict[str, Any] = cfg.get("instr_banks") or {}
    banks: list[dict[str, Any]] = flash_cfg.get("banks") or []
    if not banks:
        raise ValueError("the platform map has no instr_banks.banks")
    chosen = [b for b in banks if bank in (None, str(b["name"]))]
    if not chosen:
        raise ValueError(f"the platform map has no bank {bank}")
    base = int(chosen[0]["base"])
    payload = b"".join(w.to_bytes(4, "little") for w in bank_stub_words(entry))
    head = flash_image.pack(payload, 1, int(chosen[0]["size"]))
    if entry < base + len(head):
        raise ValueError(
            f"the entry {entry:#x} is inside the header and the payload "
            f"of the bank at {base:#x}"
        )
    gap = bytes(entry - base - len(head))
    return head + gap + code, base
