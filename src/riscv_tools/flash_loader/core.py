"""Primitivas do carregador de instruções, um mem_edit para a FLASH.

O carregador é uma instância de Virtual JTAG na frente da segunda porta
da memória de instruções (ver docs/pt-br/rom/flash_loader.md do Memory).
Ele só grava com o core parado, e soltar o core o reinicia pela memória
de boot. Os endereços aqui são endereços de palavra contados do início
do IP da memória de instruções. É só mecanismo, sem política: quem chama
decide o que carregar.
"""

import tempfile
from collections.abc import Sequence
from pathlib import Path

from riscv_tools.jtag import JtagLink, run_tcl

_WORD_MASK = 0xFFFFFFFF
_TCL = "flash_loader.tcl"


def image_checksum(first_word: int, words: Sequence[int]) -> int:
    """Devolve a soma que o carregador mantém das palavras que grava.

    Parameters
    ----------
    first_word : int
        Endereço de palavra da primeira palavra da imagem.
    words : sequence of int
        Os valores de 32 bits, na ordem dos endereços.

    Returns
    -------
    int
        A soma de cada palavra e do endereço dela, módulo 2**32.
    """
    return sum(w + first_word + i for i, w in enumerate(words)) & _WORD_MASK


def halt(link: JtagLink) -> None:
    """Para o core, o que dá a segunda porta ao carregador.

    Parameters
    ----------
    link : JtagLink
        Com qual cabo/chip JTAG falar.

    Returns
    -------
    None
    """
    run_tcl(link, _TCL, "halt")


def release(link: JtagLink) -> None:
    """Solta o core, que reinicia pela memória de boot.

    Parameters
    ----------
    link : JtagLink
        Com qual cabo/chip JTAG falar.

    Returns
    -------
    None
    """
    run_tcl(link, _TCL, "run")


def read_words(
    link: JtagLink, word_address: int, word_count: int = 1
) -> list[int]:
    """Para o core e lê palavras de instrução contíguas.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    word_address : int
        Endereço de palavra da primeira palavra.
    word_count : int, optional
        Quantas palavras contíguas ler. O padrão é 1.

    Returns
    -------
    list of int
        Os word_count valores lidos, na ordem dos endereços. O core fica
        parado.

    Raises
    ------
    RuntimeError
        A saída do script não tinha a linha "WORDS=" esperada.
    """
    result = run_tcl(link, _TCL, "read", word_address, word_count)
    for line in result.stdout.splitlines():
        if line.startswith("WORDS="):
            return [int(w) for w in line.split("=", 1)[1].split()]
    raise RuntimeError(f"{_TCL} produced no WORDS= line:\n{result.stdout}")


def load_image(
    link: JtagLink,
    words: Sequence[int],
    word_address: int = 0,
    *,
    restart: bool = True,
) -> None:
    """Grava uma imagem de instruções com o core parado e a confere.

    Uma sessão JTAG para o core, grava as palavras em varreduras longas,
    compara a contagem e a soma que o carregador informa com as da
    imagem e solta o core quando restart é verdadeiro.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG gravar.
    words : sequence of int
        Os valores de 32 bits, na ordem dos endereços.
    word_address : int, optional
        Endereço de palavra da primeira palavra. O padrão é 0.
    restart : bool, optional
        Solta o core depois da conferência, para que ele rode a imagem
        nova pela memória de boot. O padrão é True. Com False, o core
        fica parado até release ser chamada.

    Returns
    -------
    None

    Raises
    ------
    subprocess.CalledProcessError
        O script falhou, por exemplo porque a imagem chegou errada.
    """
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "image.txt"
        image.write_text("".join(f"{w & _WORD_MASK:08x}\n" for w in words))
        run_tcl(
            link,
            _TCL,
            "load",
            word_address,
            image,
            len(words),
            image_checksum(word_address, words),
            "run" if restart else "hold",
        )
