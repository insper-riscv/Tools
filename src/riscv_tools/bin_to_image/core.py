"""Converte um .bin plano nos formatos de hardware e simulação.

Os formatos são .mif e .hex. É uma responsabilidade separada da do
`compiler` (fonte -> .elf/.bin): este módulo só mexe num binário plano
já compilado, nunca num compilador. Também não há interação com JTAG ou
hardware, que é trabalho do rom_writer e do ram_zero.
"""

import struct
from pathlib import Path

_WORD = struct.Struct("<I")


def mif_text(depth: int, content: list[str]) -> str:
    """Monta o texto de um .mif com palavras de 32 bits em hexadecimal.

    Parameters
    ----------
    depth : int
        Profundidade em palavras da memória que o .mif descreve.
    content : list of str
        As linhas entre `CONTENT BEGIN` e `END;`.

    Returns
    -------
    str
        O .mif completo, terminado em quebra de linha.
    """
    lines = [
        "WIDTH=32;",
        f"DEPTH={depth};",
        "",
        "ADDRESS_RADIX=HEX;",
        "DATA_RADIX=HEX;",
        "",
        "CONTENT BEGIN",
        *content,
        "END;",
    ]
    return "\n".join(lines) + "\n"


def read_words(bin_path: Path, pad_words: int = 0) -> list[int]:
    """Lê um binário plano como palavras de 32 bits little-endian.

    O `objcopy -O binary` começa o arquivo no menor endereço do ELF,
    então uma imagem de memória de instruções ligada em 0x800 cairia na
    palavra 0. O pad_words restaura o índice real da palavra.

    Parameters
    ----------
    bin_path : Path
        Caminho do .bin plano (por exemplo, de `objcopy -O binary`). É
        completado com zeros até o próximo múltiplo de 4 bytes quando o
        tamanho não é múltiplo de 4.
    pad_words : int, optional
        Palavras zero antes do conteúdo do arquivo, para uma memória
        endereçada a partir de uma base diferente de zero (por exemplo,
        uma memória de instruções ligada em 0x800). Padrão 0.

    Returns
    -------
    list of int
        `pad_words` zeros seguidos do conteúdo do arquivo como inteiros
        sem sinal de 32 bits, na ordem do arquivo.
    """
    data = Path(bin_path).read_bytes()
    if len(data) % 4:
        data += b"\x00" * (4 - len(data) % 4)
    return [0] * pad_words + [w for (w,) in _WORD.iter_unpack(data)]


def bin_to_mif(
    bin_path: Path, mif_path: Path, depth: int, pad_words: int = 0
) -> int:
    """Passa um .bin plano RV32 para um .mif da Intel/Altera.

    Serve a um IP de memória que o Quartus lê na síntese ou a uma
    escrita da profundidade toda pelo editor de memória em sistema
    (mem_edit.write_full).

    Parameters
    ----------
    bin_path : Path
        Caminho do .bin plano de origem.
    mif_path : Path
        Caminho do .mif a escrever (sobrescrito se já existir).
    depth : int
        Profundidade total em palavras da memória de destino. Os
        endereços além das palavras do programa são preenchidos com zero
        por uma entrada de faixa do MIF.
    pad_words : int, optional
        Palavras zero antes do conteúdo do arquivo, para uma memória
        endereçada a partir de uma base diferente de zero (por exemplo,
        uma memória de instruções ligada em 0x800). Padrão 0.

    Returns
    -------
    int
        O número de palavras escritas (<= depth), as lidas de bin_path
        mais os `pad_words` zeros antes delas.

    Raises
    ------
    ValueError
        bin_path tem mais palavras que depth.
    """
    words = read_words(bin_path, pad_words=pad_words)
    if len(words) > depth:
        raise ValueError(
            f"{bin_path}: program is {len(words)} words, "
            f"memory only holds {depth}"
        )

    content = [f"    {i:04X} : {w:08X};" for i, w in enumerate(words)]
    if len(words) < depth:
        content.append(f"    [{len(words):04X}..{depth - 1:04X}] : 00000000;")

    Path(mif_path).write_text(mif_text(depth, content), encoding="utf-8")
    return len(words)


def bin_to_hex(bin_path: Path, hex_path: Path, pad_words: int = 0) -> int:
    """Passa um .bin plano RV32 para hex puro, uma palavra por linha.

    É o formato que um testbench de simulação cocotb/GHDL carrega.

    Parameters
    ----------
    bin_path : Path
        Caminho do .bin plano de origem.
    hex_path : Path
        Caminho do .hex a escrever (sobrescrito se já existir).
    pad_words : int, optional
        Palavras zero antes do conteúdo do arquivo, para uma memória
        endereçada a partir de uma base diferente de zero (por exemplo,
        uma memória de instruções ligada em 0x800). Padrão 0.

    Returns
    -------
    int
        O número de palavras escritas.
    """
    words = read_words(bin_path, pad_words=pad_words)
    Path(hex_path).write_text(
        "\n".join(f"{w:08X}" for w in words) + "\n", encoding="utf-8"
    )
    return len(words)
