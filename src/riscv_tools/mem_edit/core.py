"""Primitivas genéricas do In-System Memory Content Editor.

Compartilhadas por rom_writer/ram_zero/ram_dump/htif. É só mecanismo,
sem política, e cada um desses módulos decide QUAL instância, endereço e
conteúdo usar.
"""

from collections.abc import Sequence
from pathlib import Path

from riscv_tools.jtag import JtagLink, run_tcl

_WORD_BITS = 32


def write_full(link: JtagLink, instance: int, mif_path: Path) -> None:
    """Sobrescreve a profundidade INTEIRA de uma memória com um .mif.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    instance : int
        Índice da instância do In-System Memory Content Editor da
        memória de destino (o Quartus os atribui na ordem de declaração
        no projeto).
    mif_path : Path
        Caminho do .mif cujo conteúdo substitui a profundidade inteira
        da instância.

    Returns
    -------
    None
    """
    run_tcl(link, "write_full.tcl", instance, mif_path)


def write_full_multi(
    link: JtagLink, instances: Sequence[int], mif_path: Path
) -> None:
    """Sobrescreve toda a profundidade de várias instâncias com um .mif.

    Escreve todas as instâncias em uma única sessão JTAG em vez de uma
    chamada a write_full() para cada, o que evita o custo de abrir e
    fechar quando uma memória é duplicada em instâncias que precisam ter
    o mesmo conteúdo (ver rom_writer.write_rom).

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    instances : sequence of int
        Índices das instâncias do In-System Memory Content Editor a
        escrever, todas recebem exatamente o mesmo conteúdo, em ordem.
    mif_path : Path
        Caminho do .mif cujo conteúdo substitui a profundidade inteira
        de cada instância.

    Returns
    -------
    None
    """
    run_tcl(link, "write_full_multi.tcl", mif_path, *instances)


def write_word(
    link: JtagLink, instance: int, word_offset: int, value: int
) -> None:
    """Sobrescreve exatamente uma palavra, sem tocar no resto.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    instance : int
        Índice da instância do In-System Memory Content Editor da
        memória de destino.
    word_offset : int
        Endereço de palavra (não de byte) a escrever.
    value : int
        Valor sem sinal de 32 bits a escrever em word_offset.

    Returns
    -------
    None
    """
    run_tcl(link, "write_word.tcl", instance, word_offset, value)


def read_words(
    link: JtagLink, instance: int, word_offset: int, word_count: int = 1
) -> list[int]:
    """Lê N palavras contíguas de uma instância de memória.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    instance : int
        Índice da instância do In-System Memory Content Editor da
        memória de destino.
    word_offset : int
        Endereço de palavra (não de byte) da primeira palavra a ler.
    word_count : int, optional
        Quantas palavras contíguas ler, a partir de word_offset. O
        padrão é 1.

    Returns
    -------
    list of int
        Os word_count valores lidos, em ordem de endereço (word_offset
        primeiro).

    Raises
    ------
    RuntimeError
        A saída do script tcl não continha a linha de resposta "WORDS="
        esperada.
    """
    result = run_tcl(link, "read_words.tcl", instance, word_offset, word_count)
    for line in result.stdout.splitlines():
        if line.startswith("WORDS="):
            return _decode_words(line.split("=", 1)[1].split(), word_count)
    raise RuntimeError(
        f"read_words.tcl produced no WORDS= line:\n{result.stdout}"
    )


def _decode_words(tokens: list[str], word_count: int) -> list[int]:
    """Decodifica as palavras que o editor de memória devolve.

    O editor responde com strings de bits, um bit por caractere, nas
    quais várias palavras vêm coladas, com o maior endereço primeiro.
    Qualquer outra resposta é lida como um número decimal por palavra.

    Parameters
    ----------
    tokens : list of str
        Os valores da linha `WORDS=`.
    word_count : int
        Quantas palavras foram pedidas.

    Returns
    -------
    list of int
        As palavras em ordem de endereço.

    Raises
    ------
    RuntimeError
        A resposta não contém `word_count` palavras.
    """
    packed = bool(tokens) and all(
        set(token) <= {"0", "1"} and len(token) % _WORD_BITS == 0
        for token in tokens
    )
    if packed:
        bits = "".join(tokens)
        words = [
            int(bits[start : start + _WORD_BITS], 2)
            for start in range(len(bits) - _WORD_BITS, -1, -_WORD_BITS)
        ]
    else:
        words = [int(token) for token in tokens]
    if len(words) != word_count:
        raise RuntimeError(
            f"the memory editor returned {len(words)} words, not {word_count}"
        )
    return words


def dump(link: JtagLink, instance: int, out_mif: Path) -> None:
    """Salva o conteúdo inteiro de uma instância de memória em um .mif.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    instance : int
        Índice da instância do In-System Memory Content Editor da
        memória de destino.
    out_mif : Path
        Caminho onde gravar o .mif (sobrescrito se já existir).

    Returns
    -------
    None
    """
    run_tcl(link, "dump_mem.tcl", instance, out_mif)
