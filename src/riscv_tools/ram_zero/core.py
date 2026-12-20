"""Zera por JTAG as palavras de uma instância da memória de dados."""

import sys
import tempfile
from pathlib import Path

from riscv_tools import mem_edit, ram_target, sdram_debug
from riscv_tools.bin_to_image import mif_text
from riscv_tools.jtag import JtagLink


def _blank_mif(depth: int) -> Path:
    """Monta um .mif de profundidade completa, todo zerado.

    mem_edit.write_full sempre sobrescreve a instância inteira, então
    "zerar" é só "escrever isto", sem precisar de uma primitiva dedicada
    de zeramento do lado do Quartus.

    Parameters
    ----------
    depth : int
        Profundidade em palavras da instância de memória alvo; o .mif
        cobre os endereços [0, depth), todos zero.

    Returns
    -------
    Path
        Caminho de um arquivo temporário recém-criado com o conteúdo do
        .mif. O chamador é responsável por apagá-lo.
    """
    text = mif_text(depth, [f"    [0000..{depth - 1:04X}] : 00000000;"])
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".mif", delete=False, encoding="utf-8"
    ) as f:
        f.write(text)
    return Path(f.name)


def zero_ram(
    link: JtagLink, data_mem_instance: ram_target.RamTarget, data_words: int
) -> None:
    """Zera por JTAG a memória de dados, sem reprogramar.

    As partes de uma SegmentedRam guardadas em lógica (storage: lut) não
    são zeradas; um aviso vai para o stderr. Útil entre execuções quando
    o próprio caminho de reinício do programa não zera a memória de
    dados, como em um teste de memória que a compara inteira.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    data_mem_instance : RamTarget
        Como a memória de dados é alcançada: um índice de instância,
        SdramDebugRam para um chip, ou as partes de uma SegmentedRam.
    data_words : int
        Profundidade em palavras da memória de dados; toda palavra em
        [0, data_words) é zerada. Uma SegmentedRam usa o tamanho de cada
        parte no lugar.

    Returns
    -------
    None
    """
    if isinstance(data_mem_instance, ram_target.SegmentedRam):
        for part in data_mem_instance.parts:
            if part.target is None:
                # A memória em lógica só zera ao programar o FPGA.
                print(
                    f"ram zero: the memory at word {part.first:#x} is kept "
                    "in logic (storage: lut) and was not zeroed",
                    file=sys.stderr,
                )
                continue
            zero_ram(link, part.target, part.words)
        return
    if isinstance(data_mem_instance, ram_target.SdramDebugRam):
        sdram_debug.fill(
            ram_target.debug_link(link, data_mem_instance),
            data_mem_instance.chip_words,
            data_words,
            0,
        )
        return
    blank = _blank_mif(data_words)
    try:
        mem_edit.write_full(link, data_mem_instance, blank)
    finally:
        blank.unlink(missing_ok=True)
