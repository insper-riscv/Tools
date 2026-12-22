"""Onde a memória de dados fica e como o host a alcança.

Uma memória de dados dentro da FPGA é uma instância de memória do
In-System Memory Content Editor, identificada pelo índice da instância
(um int). Uma memória de dados fora da FPGA, como a SDRAM ou a SRAM, é
alcançada pela porta de debug dela (SdramDebugRam). Uma memória de dados
formada por várias memórias, ou em uma SRAM compartilhada com as
instruções, é listada em memory.data_segments e alcançada parte por
parte (SegmentedRam). Os chamadores recebem um RamTarget e trabalham com
qualquer um deles. Os deslocamentos em palavras contam a partir da base
da memória de dados (memory.data_base).
"""

import tempfile
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, cast

from riscv_tools import mem_edit, mem_validator, sdram_debug, sdram_windows
from riscv_tools.bin_to_image import mif_text
from riscv_tools.config_schema import raw_section, view
from riscv_tools.config_views import DataBase
from riscv_tools.jtag import JtagLink

_WORD = 4


@dataclass(frozen=True)
class SdramDebugRam:
    """A memória de dados é um chip alcançado pela porta de debug JTAG.

    Parameters
    ----------
    chip_words : int, optional
        A palavra do chip em que a memória de dados começa (o
        deslocamento da janela dela sobre 4); 0 quando a memória de
        dados é o chip inteiro ou o começa.
    instance : int, optional
        A instância Virtual JTAG da porta de debug; None mantém a da
        conexão.
    """

    chip_words: int = 0
    instance: int | None = None


@dataclass(frozen=True)
class RamPart:
    """Uma memória de uma SegmentedRam.

    Parameters
    ----------
    first : int
        Deslocamento em palavras, a partir da base da memória de dados,
        em que a memória começa.
    words : int
        As palavras dela.
    target : int, SdramDebugRam or None
        Como ela é alcançada; None para uma memória mantida em lógica,
        que o JTAG não alcança.
    """

    first: int
    words: int
    target: int | SdramDebugRam | None


@dataclass(frozen=True)
class SegmentedRam:
    """A memória de dados são várias memórias, com buracos permitidos.

    Parameters
    ----------
    parts : tuple of RamPart
        As memórias, em ordem de endereço. Uma palavra que nenhuma
        memória guarda (um buraco) fica fora da memória de dados para o
        host.
    """

    parts: tuple[RamPart, ...]


RamTarget = int | SdramDebugRam | SegmentedRam


def debug_link(link: JtagLink, target: SdramDebugRam) -> JtagLink:
    """Aponta a conexão para a porta de debug de um alvo.

    Parameters
    ----------
    link : JtagLink
        Qual cabo/chip JTAG.
    target : SdramDebugRam
        O chip.

    Returns
    -------
    JtagLink
        A conexão com a instância do alvo, quando ele nomeia uma.
    """
    if target.instance is None:
        return link
    return replace(link, sdram_instance=target.instance)


def spans(
    target: SegmentedRam, word_offset: int, word_count: int
) -> Iterator[tuple[RamPart, int, int]]:
    """Divide uma sequência de palavras entre as memórias que a guardam.

    Parameters
    ----------
    target : SegmentedRam
        As memórias.
    word_offset : int
        Deslocamento em palavras da primeira palavra, a partir da base
        da memória de dados.
    word_count : int
        Quantas palavras.

    Yields
    ------
    tuple of (RamPart, int, int)
        A memória, a primeira palavra contada a partir do começo dela e
        quantas são.

    Raises
    ------
    ValueError
        Uma palavra está fora de todas as memórias.
    """
    end = word_offset + word_count
    for part in target.parts:
        low = max(word_offset, part.first)
        high = min(end, part.first + part.words)
        overlaps = low < high
        if overlaps and low == word_offset:
            yield part, low - part.first, high - low
            word_offset = high
    if word_offset < end:
        raise ValueError(
            f"word {word_offset:#x} is outside the data region: no data "
            "memory "
            "holds it (a hole between memories)"
        )


def reachable(part: RamPart) -> int | SdramDebugRam:
    """Dá como o host alcança uma memória de uma SegmentedRam.

    Parameters
    ----------
    part : RamPart
        A memória.

    Returns
    -------
    int or SdramDebugRam
        O alvo dela.

    Raises
    ------
    ValueError
        A memória é mantida em lógica (memory.data storage: lut).
    """
    if part.target is None:
        raise ValueError(
            f"the data memory at word {part.first:#x} of the data "
            "region is kept in "
            "logic (storage: lut) and JTAG cannot reach it"
        )
    return part.target


def _segment(cfg: dict[str, Any], link: JtagLink | None, raw: Any) -> RamPart:
    """Lê uma entrada de memory.data_segments."""
    first = (
        int(raw["base"]) - int(view(cfg, "memory", DataBase).data_base)
    ) // _WORD
    words = int(raw["size"]) // _WORD
    if raw["backend"] == "lut":
        return RamPart(first, words, None)
    if raw["backend"] == "sdram_debug":
        chip = SdramDebugRam(int(raw["chip_word"]), int(raw["instance"]))
        return RamPart(first, words, chip)
    if link is None:
        raise ValueError("a data memory instance needs the JTAG link")
    named = {"quartus": {"data_mem_name": raw["name"]}}
    return RamPart(first, words, mem_edit.ram_instance(link, named))


def _segmented(
    cfg: dict[str, Any], link: JtagLink | None
) -> SegmentedRam | None:
    """Dá o alvo de uma memória de dados listada memória por memória."""
    memory = raw_section(cfg, "memory")
    listed = cast("list[Any]", memory.get("data_segments") or [])
    if not listed:
        return None
    found = [_segment(cfg, link, raw) for raw in listed]
    return SegmentedRam(tuple(sorted(found, key=lambda part: part.first)))


def target_from_config(
    cfg: dict[str, Any], link: JtagLink | None = None
) -> RamTarget:
    """Escolhe como alcançar a memória de dados pela config do projeto.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração mesclada do projeto; quartus.data_backend é
        "ismce" (o padrão, uma instância de memória da FPGA dada por
        quartus.data_mem_name, ou por quartus.data_mem_instance quando
        não há nome) ou "sdram_debug". Com memory.data_segments a lista
        decide, e quartus não é lido.
    link : JtagLink, optional
        A qual cabo/chip JTAG perguntar pelas instâncias; só é
        necessário quando a memória de dados é dada pelo nome.

    Returns
    -------
    int, SdramDebugRam or SegmentedRam
        O índice da instância ISMCE da memória de dados, SdramDebugRam,
        ou as partes de memory.data_segments.

    Raises
    ------
    ValueError
        quartus.data_backend não é um dos dois backends, ou a memória de
        dados é dada pelo nome e nenhuma conexão foi passada, ou a
        memória de dados é mantida em lógica (memory.data_storage).
    mem_edit.MemNameError
        O nome da memória de dados não está na placa.
    """
    memory = raw_section(cfg, "memory")
    if memory.get("data_storage") == "lut":
        raise ValueError(
            "the data memory is kept in logic (memory.data storage: lut) "
            "and JTAG cannot reach it: tests, tohost, ram load, dump and "
            "zero need storage: block"
        )
    segmented = _segmented(cfg, link)
    if segmented is not None:
        return segmented
    quartus = cfg["quartus"]
    backend = quartus.get("data_backend", "ismce")
    if backend == "sdram_debug":
        window = sdram_windows.windows_from_config(cfg).get("DATA")
        return SdramDebugRam(0 if window is None else window.offset // 4)
    if backend == "ismce":
        if quartus.get("data_mem_name") and link is None:
            raise ValueError("quartus.data_mem_name needs the JTAG link")
        return mem_edit.ram_instance(cast(JtagLink, link), cfg)
    raise ValueError(
        "quartus.data_backend must be 'ismce' or 'sdram_debug', "
        f"not {backend!r}"
    )


def read_words(
    link: JtagLink, target: RamTarget, word_offset: int, word_count: int = 1
) -> list[int]:
    """Lê palavras contíguas da memória de dados.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    target : RamTarget
        Como a memória de dados é alcançada.
    word_offset : int
        Deslocamento em palavras da primeira palavra, a partir da base
        da memória de dados.
    word_count : int, optional
        Quantas palavras contíguas ler. O padrão é 1.

    Returns
    -------
    list of int
        Os valores lidos, em ordem de endereço.
    """
    if isinstance(target, SegmentedRam):
        found: list[int] = []
        for part, first, count in spans(target, word_offset, word_count):
            found += read_words(link, reachable(part), first, count)
        return found
    if isinstance(target, SdramDebugRam):
        return sdram_debug.read_words(
            debug_link(link, target),
            target.chip_words + word_offset,
            word_count,
        )
    return mem_edit.read_words(link, target, word_offset, word_count)


def write_word(
    link: JtagLink, target: RamTarget, word_offset: int, value: int
) -> None:
    """Escreve uma palavra da memória de dados.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    target : RamTarget
        Como a memória de dados é alcançada.
    word_offset : int
        Deslocamento em palavras a partir da base da memória de dados.
    value : int
        Valor sem sinal de 32 bits a escrever.

    Returns
    -------
    None
    """
    if isinstance(target, SegmentedRam):
        for part, first, _ in spans(target, word_offset, 1):
            write_word(link, reachable(part), first, value)
    elif isinstance(target, SdramDebugRam):
        sdram_debug.write_word(
            debug_link(link, target), target.chip_words + word_offset, value
        )
    else:
        mem_edit.write_word(link, target, word_offset, value)


def _patch_instance(
    link: JtagLink, instance: int, first: int, words: Sequence[int]
) -> None:
    """Reescreve uma instância de memória com algumas palavras trocadas.

    O editor escreve uma palavra por sessão, então um bloco é gravado
    lendo a instância inteira e escrevendo-a de volta uma vez.
    """
    with tempfile.TemporaryDirectory() as tmp:
        image = Path(tmp) / "ram.mif"
        mem_edit.dump(link, instance, image)
        content = mem_validator.parse_mif_words(image)
        content |= dict(enumerate(words, start=first))
        depth = max(content) + 1
        lines = [
            f"    {i:04X} : {content.get(i, 0):08X};" for i in range(depth)
        ]
        image.write_text(mif_text(depth, lines), "utf-8")
        mem_edit.write_full(link, instance, image)


def write_words(
    link: JtagLink,
    target: RamTarget,
    word_offset: int,
    words: Sequence[int],
) -> None:
    """Escreve palavras contíguas da memória de dados.

    Parameters
    ----------
    link : JtagLink
        Em qual cabo/chip JTAG escrever.
    target : RamTarget
        Como a memória de dados é alcançada.
    word_offset : int
        Deslocamento em palavras da primeira palavra, a partir da base
        da memória de dados.
    words : sequence of int
        Os valores de 32 bits, em ordem de endereço.
    """
    if isinstance(target, SegmentedRam):
        done = 0
        for part, first, count in spans(target, word_offset, len(words)):
            write_words(
                link, reachable(part), first, words[done : done + count]
            )
            done += count
    elif isinstance(target, SdramDebugRam):
        sdram_debug.load_words(
            debug_link(link, target), target.chip_words + word_offset, words
        )
    else:
        _patch_instance(link, target, word_offset, words)


def sparse_mif_words(
    link: JtagLink, target: RamTarget, words: Sequence[int], out_mif: Path
) -> None:
    """Salva em um .mif só as palavras dadas da memória de dados.

    Uma memória de dados de 64 MB não pode ser lida inteira por JTAG, e
    um golden verifica poucas palavras. O arquivo tem uma linha por
    palavra, que o mem_validator lê como qualquer outro dump.

    Parameters
    ----------
    link : JtagLink
        De qual cabo/chip JTAG ler.
    target : RamTarget
        Como a memória de dados é alcançada.
    words : sequence of int
        Deslocamentos em palavras a salvar (em qualquer ordem, com
        repetições permitidas).
    out_mif : Path
        Caminho em que gravar o .mif (sobrescrito se já existir).

    Returns
    -------
    None
    """
    ordered = sorted(set(words))
    values: dict[int, int] = {}
    start = 0
    while start < len(ordered):
        end = start
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        run = ordered[start : end + 1]
        values |= dict(
            zip(run, read_words(link, target, run[0], len(run)), strict=True)
        )
        start = end + 1
    lines = [
        "WIDTH=32;",
        f"DEPTH={len(ordered)};",
        "ADDRESS_RADIX=HEX;",
        "DATA_RADIX=HEX;",
        "CONTENT BEGIN",
        *[
            f"  {offset:X} : {value:08X};"
            for offset, value in sorted(values.items())
        ],
        "END;",
    ]
    out_mif.write_text("\n".join(lines) + "\n")
