"""Reparte a imagem do programa entre várias memórias de instrução.

O programa é ligado no envelope das memórias e o seu `.mif` tem a
palavra 0 na origem do armazenamento (`memory.instr_origin`, 0 por
padrão). Cada bloco do FPGA lê o seu arquivo no
bitstream:

- `init.mif`, o da primeira memória emulada, conta da origem, como o
  da memória de instruções única;
- `init_flash<posição>.mif`, o de cada emulada depois dela, começa na
  base dela.

A NOR e a SDRAM não têm arquivo no bitstream. Em execução só a primeira
memória é gravada, então um programa que passa dela é recusado.
"""

from pathlib import Path
from typing import Any, cast

from riscv_tools import bin_to_image, mem_validator
from riscv_tools.config_schema import raw_section
from riscv_tools.memory_map.parts import Extent, Part

FIRST_IMAGE = "init.mif"
_WORD = 4


def words_of(mif_path: Path) -> list[int]:
    """Lê um `.mif` como a lista das palavras a partir do endereço 0.

    Parameters
    ----------
    mif_path : Path
        O arquivo.

    Returns
    -------
    list of int
        Uma palavra por endereço até o último que o arquivo define; os
        omitidos são zero.
    """
    found = mem_validator.parse_mif_words(mif_path)
    return [found.get(i, 0) for i in range(max(found, default=-1) + 1)]


def _mif(words: list[int], depth: int) -> str:
    """Escreve um `.mif` de `depth` palavras, completado com zeros."""
    kept = words[:depth]
    content = [f"    {i:04X} : {w:08X};" for i, w in enumerate(kept)]
    if len(kept) < depth:
        content.append(f"    [{len(kept):04X}..{depth - 1:04X}] : 00000000;")
    return bin_to_image.mif_text(depth, content)


def split(
    several: list[Part], words: list[int], origin: int = 0
) -> dict[str, str]:
    """Reparte as palavras do programa pelos arquivos do bitstream.

    Parameters
    ----------
    several : list of Part
        As memórias de instrução.
    words : list of int
        O programa, palavra 0 em `origin`; vazio zera tudo.
    origin : int, optional
        O endereço da primeira palavra do programa (`instr_origin`),
        da configuração; 0 por padrão.

    Returns
    -------
    dict of {str: str}
        O texto de cada arquivo, por nome, um por memória emulada.
    """
    files: dict[str, str] = {}
    for part in several:
        if part.device is not None:
            continue
        depth = part.storage_bytes // _WORD
        last = (part.end - origin) // _WORD
        if part.index == 0:
            # A primeira conta da origem, que é a do próprio programa.
            files[FIRST_IMAGE] = _mif(words[:last], depth)
        else:
            own = words[(part.base - origin) // _WORD : last]
            files[f"init_flash{part.index}.mif"] = _mif(own, depth)
    return files


def emulated_of(cfg: dict[str, Any]) -> list[Part]:
    """Lê da configuração as memórias emuladas entre várias.

    Parameters
    ----------
    cfg : dict of {str: Any}
        A configuração do projeto: `memory.instr_emulated`, que a
        plataforma deriva.

    Returns
    -------
    list of Part
        As memórias; vazia com uma só memória de instruções.
    """
    memory = raw_section(cfg, "memory")
    listed = cast("list[dict[str, int]]", memory.get("instr_emulated") or [])
    return [
        Part(
            item["index"],
            "emulated",
            Extent(item["base"], item["size"]),
            {},
        )
        for item in listed
    ]


def write(
    folder: Path, several: list[Part], mif_path: Path, origin: int = 0
) -> None:
    """Grava na pasta do projeto os arquivos de cada memória.

    Parameters
    ----------
    folder : Path
        A pasta do projeto do Quartus.
    several : list of Part
        As memórias emuladas; vazia não grava nada.
    mif_path : Path
        O `.mif` do programa inteiro.
    origin : int, optional
        O endereço da primeira palavra do `.mif`.
    """
    if not several:
        return
    for name, text in split(several, words_of(mif_path), origin).items():
        (folder / name).write_text(text, encoding="utf-8")


def first_only(mif_path: Path, end: int) -> Path:
    """Corta o `.mif` de um programa que cabe na primeira memória.

    Parameters
    ----------
    mif_path : Path
        O `.mif` do programa, palavra 0 no endereço 0 do mapa.
    end : int
        O primeiro byte depois da primeira memória.

    Returns
    -------
    Path
        O próprio arquivo, quando ele não passa da memória, ou uma cópia
        ao lado dele só com a parte dela.

    Raises
    ------
    ValueError
        Se alguma palavra depois da primeira memória não é zero.
    """
    words = words_of(mif_path)
    limit = end // _WORD
    if len(words) <= limit:
        return mif_path
    if any(words[limit:]):
        raise ValueError(
            f"the program goes past the first instruction memory (ends at "
            f"0x{end:08X}), and only that memory is written at run time: "
            "the others come from the bitstream (rebuild the project) or "
            "from programming their chip beforehand"
        )
    cut = mif_path.with_name(f"{mif_path.stem}.first.mif")
    cut.write_text(_mif(words, limit), encoding="utf-8")
    return cut
