"""Salva o conteúdo de uma RAM em um .mif por JTAG."""

import struct
from collections.abc import Callable, Sequence
from pathlib import Path

from riscv_tools import mem_edit, ram_target, sdram_debug
from riscv_tools.jtag import JtagLink
from riscv_tools.sdram_windows import WORD_BYTES, Window


def dump_ram(
    link: JtagLink,
    data_mem_instance: ram_target.RamTarget,
    out_mif: Path,
    words: Sequence[int] | None = None,
) -> None:
    """Salva o conteúdo da memória de dados em um .mif por JTAG.

    Usado nos testes de memória, em que só o resultado PASS/FAIL não
    basta. Uma memória de dados dentro da FPGA é salva inteira (words
    não é necessário). Uma memória de dados na SDRAM é grande demais
    para ler inteira por JTAG, então só as palavras dadas são salvas.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    data_mem_instance : RamTarget
        Como a memória de dados é alcançada: o índice da instância da
        memória de dados no In-System Memory Content Editor,
        SdramDebugRam para uma memória de dados na SDRAM, ou uma
        SegmentedRam (ver ram_target).
    out_mif : Path
        Caminho em que gravar o .mif (sobrescrito se já existir).
    words : sequence of int, optional
        Deslocamentos em palavras, a partir da base da memória de dados,
        a salvar. Obrigatório para SdramDebugRam e SegmentedRam,
        ignorado para uma instância de memória da FPGA.

    Returns
    -------
    None

    Raises
    ------
    ValueError
        A memória de dados não é uma instância da FPGA (está na SDRAM ou
        é segmentada) e nenhuma palavra foi dada.
    """
    if not isinstance(data_mem_instance, int):
        if words is None:
            raise ValueError(
                "the data memory is the SDRAM: it is too big to dump whole, "
                "give the words to save"
            )
        ram_target.sparse_mif_words(link, data_mem_instance, words, out_mif)
        return
    mem_edit.dump(link, data_mem_instance, out_mif)


# Palavras lidas por chamada ao ler uma região inteira; limita o tamanho
# do arquivo de resposta do script.
REGION_CHUNK_WORDS = 1 << 16


def dump_region(
    link: JtagLink,
    window: Window,
    start: int,
    length: int,
    report: Callable[[str], None] | None = None,
) -> bytes:
    """Lê um trecho de uma região da SDRAM, em rajada quando há.

    Parameters
    ----------
    link : JtagLink
        A placa.
    window : Window
        A janela da região (`FLASH` ou `RAM`).
    start : int
        O endereço de byte do SoC do primeiro byte, alinhado a palavra.
    length : int
        Quantos bytes ler, múltiplo de uma palavra.
    report : callable, optional
        Recebe uma linha de progresso por bloco lido.

    Returns
    -------
    bytes
        O conteúdo do trecho, em ordem de endereço.

    Raises
    ------
    ValueError
        Se o trecho não é de palavras ou sai da região.
    """
    if length <= 0 or length % WORD_BYTES:
        raise ValueError("the range must be a positive number of words")
    if not window.contains(start, length):
        raise ValueError(
            f"[0x{start:08x}, 0x{start + length:08x}) is outside "
            f"{window.name} [0x{window.base:08x}, 0x{window.end:08x})"
        )
    first = window.word_address(start)
    total = length // WORD_BYTES
    burst = sdram_debug.capabilities(link).stream_words
    out = bytearray()
    for done in range(0, total, REGION_CHUNK_WORDS):
        count = min(REGION_CHUNK_WORDS, total - done)
        words = sdram_debug.stream_read(link, first + done, count, burst)
        out += struct.pack(f"<{len(words)}I", *words)
        if report is not None:
            report(f"{done + count}/{total} words")
    return bytes(out)


def save_region(out: Path, window: Window, start: int, data: bytes) -> None:
    """Grava o trecho lido, em binário ou em `.mif`.

    Parameters
    ----------
    out : Path
        O arquivo; a extensão `.bin` grava os bytes, qualquer outra
        grava um `.mif` com uma linha por palavra.
    window : Window
        A janela da região.
    start : int
        O endereço de byte do SoC do primeiro byte.
    data : bytes
        O trecho lido.
    """
    if out.suffix == ".bin":
        out.write_bytes(data)
        return
    count = len(data) // WORD_BYTES
    words = struct.unpack(f"<{count}I", data)
    first = (start - window.base) // WORD_BYTES
    lines = [
        "WIDTH=32;",
        f"DEPTH={count};",
        "ADDRESS_RADIX=HEX;",
        "DATA_RADIX=HEX;",
        "CONTENT BEGIN",
        *[f"  {first + i:X} : {w:08X};" for i, w in enumerate(words)],
        "END;",
    ]
    out.write_text("\n".join(lines) + "\n")
