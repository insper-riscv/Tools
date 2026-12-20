"""Primitivas da porta de depuração da SDRAM, um mem_edit para fora.

A porta de depuração é um segundo mestre do controlador de SDRAM,
acessado por uma instância de Virtual JTAG (veja
docs/pt-br/ram/sdram_debug.md do Memory). Os endereços aqui são
endereços de palavra contados a partir da base da SDRAM. É só mecanismo,
sem política, e quem chama decide que palavras usar.
"""

import tempfile
from collections.abc import Sequence
from pathlib import Path

from riscv_tools.jtag import JtagLink, run_tcl

_WORD_MASK = 0xFFFFFFFF
_SDRAM_TCL = "sdram_dbg.tcl"


def write_word(
    link: JtagLink, word_address: int, value: int, byte_enable: int = 0xF
) -> None:
    """Escreve uma palavra de 32 bits da SDRAM.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo JTAG e chip escrever.
    word_address : int
        Endereço de palavra (não de byte) contado a partir da base da
        SDRAM.
    value : int
        Valor sem sinal de 32 bits a escrever.
    byte_enable : int, optional
        Quais bytes escrever, em que o bit i habilita o byte i da
        palavra. O padrão é 0xF.

    Returns
    -------
    None
    """
    run_tcl(link, _SDRAM_TCL, "write", word_address, value, byte_enable)


def read_words(
    link: JtagLink, word_address: int, word_count: int = 1
) -> list[int]:
    """Lê palavras de 32 bits contíguas da SDRAM.

    Parameters
    ----------
    link : JtagLink
        De qual cabo JTAG e chip ler.
    word_address : int
        Endereço de palavra (não de byte) da primeira palavra, contado a
        partir da base da SDRAM.
    word_count : int, optional
        Quantas palavras contíguas ler. O padrão é 1.

    Returns
    -------
    list of int
        Os word_count valores lidos, em ordem de endereço.

    Raises
    ------
    RuntimeError
        A saída do script não trouxe a linha de resposta "WORDS="
        esperada.
    """
    result = run_tcl(link, _SDRAM_TCL, "read", word_address, word_count)
    for line in result.stdout.splitlines():
        if line.startswith("WORDS="):
            return [int(w) for w in line.split("=", 1)[1].split()]
    raise RuntimeError(
        f"{_SDRAM_TCL} produced no WORDS= line:\n{result.stdout}"
    )


def fill(
    link: JtagLink, word_address: int, word_count: int, value: int = 0
) -> None:
    """Preenche na placa palavras contíguas da SDRAM com um valor.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo JTAG e chip escrever.
    word_address : int
        Endereço de palavra da primeira palavra, contado a partir da
        base da SDRAM.
    word_count : int
        Quantas palavras escrever.
    value : int, optional
        O valor de 32 bits escrito em cada palavra, com os quatro bytes
        habilitados. O padrão é 0.

    Returns
    -------
    None
    """
    run_tcl(link, _SDRAM_TCL, "fill", word_address, word_count, value)


def load_words(
    link: JtagLink, word_address: int, words: Sequence[int]
) -> None:
    """Escreve palavras de 32 bits contíguas da SDRAM numa sessão JTAG.

    É uma sessão para a imagem inteira, porque iniciar o script uma vez
    por palavra gastaria a maior parte do tempo iniciando processos.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo JTAG e chip escrever.
    word_address : int
        Endereço de palavra da primeira palavra, contado a partir da
        base da SDRAM.
    words : sequence of int
        Os valores de 32 bits, em ordem de endereço.

    Returns
    -------
    None
    """
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "image.txt"
        image.write_text("".join(f"{w & _WORD_MASK:08x}\n" for w in words))
        run_tcl(link, _SDRAM_TCL, "load", word_address, image)
