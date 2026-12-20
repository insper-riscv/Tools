"""Compara um dump de RAM com um JSON golden dos bytes esperados.

O dump de RAM é um .mif de palavras de 32 bits, em que um comando pode
dar um endereço com um ou mais valores, ou um intervalo de endereços. É
usado nos testes RV32_TEST_KIND: memory, em que só o resultado PASS/FAIL
não basta para provar que o teste fez a coisa certa, por exemplo que
gravou os valores certos na memória, e não apenas que chegou a
RV32_PASS().
"""

import json
import re
from pathlib import Path

CONTENT_RE = re.compile(
    r"CONTENT\s+BEGIN(.*)END\s*;", re.IGNORECASE | re.DOTALL
)
LINE_RE = re.compile(r"^\s*([0-9A-Fa-f]+)\s*:\s*([0-9A-Fa-f\s]+)$")
RANGE_RE = re.compile(
    r"^\s*\[([0-9A-Fa-f]+)\.\.([0-9A-Fa-f]+)\]\s*:\s*([0-9A-Fa-f\s]+)$"
)
DATA_RADIX_RE = re.compile(r"DATA_RADIX\s*=\s*(\w+)\s*;", re.IGNORECASE)
ADDRESS_RADIX_RE = re.compile(r"ADDRESS_RADIX\s*=\s*(\w+)\s*;", re.IGNORECASE)
# Comentários do .mif, `-- até o fim` e `% entre por cento %`.
_COMMENT_RE = re.compile(r"--[^\n]*|%[^%]*%")
# Nomes de radix do .mif do Quartus e a base correspondente no int().
_RADIX_TO_BASE = {"BIN": 2, "HEX": 16, "DEC": 10, "OCT": 8, "UNS": 10}
# Quantas diferenças de byte compare() imprime antes de truncar; acima
# disso a saída deixa de ser útil.
_MAX_DIFFS_SHOWN = 50
_BYTE_MASK = 0xFF


def _parse_mif_statement(
    statement: str, address_base: int, base: int
) -> dict[int, int]:
    """Interpreta um comando do CONTENT, sem o `;`.

    Parameters
    ----------
    statement : str
        `ADDR : V0 V1` ou `[START..END] : V0 V1`.
    address_base : int
        Base numérica dos endereços.
    base : int
        Base numérica dos valores.

    Returns
    -------
    dict of {int: int}
        As entradas {word_address: word_value}, vazio quando o comando
        não tem nenhuma das duas formas. Vários valores vão para
        endereços consecutivos e se repetem para preencher um intervalo.
    """
    found = RANGE_RE.match(statement) or LINE_RE.match(statement)
    if not found:
        return {}
    *bounds, listed = found.groups()
    values = [int(value, base) for value in str(listed).split()]
    start = int(str(bounds[0]), address_base)
    end = (
        int(str(bounds[1]), address_base)
        if len(bounds) > 1
        else start + len(values) - 1
    )
    return {
        address: values[index % len(values)]
        for index, address in enumerate(range(start, end + 1))
    }


def _radix(mif_path: Path, text: str, pattern: re.Pattern[str]) -> int:
    """Lê um radix do cabeçalho como base, HEX quando ele não existe."""
    found = pattern.search(text)
    radix = found.group(1).upper() if found else "HEX"
    if radix not in _RADIX_TO_BASE:
        kind = pattern.pattern.split("\\")[0]
        raise ValueError(f"{mif_path}: unsupported {kind} {radix!r}")
    return _RADIX_TO_BASE[radix]


def parse_mif_words(mif_path: Path) -> dict[int, int]:
    """Traduz o bloco CONTENT BEGIN...END; do .mif em mapa de palavras.

    Trata linhas de endereço (`ADDR : V0 V1;`) e linhas de intervalo de
    endereços do Quartus (`[START..END] : VALUE;`, usadas para preencher
    a profundidade não usada), como produzidas por
    mem_edit.dump/ram_dump.dump_ram.

    Parameters
    ----------
    mif_path : Path
        Caminho do .mif a interpretar.

    Returns
    -------
    dict of {int: int}
        Um dicionário {word_address: word_value}, com uma entrada por
        endereço de palavra coberto pelo bloco CONTENT do arquivo
        (linhas simples e intervalos expandidos).

    Raises
    ------
    ValueError
        mif_path não tem bloco CONTENT ... END;, ou o ADDRESS_RADIX ou o
        DATA_RADIX dele (padrão HEX) não é um de BIN, HEX, DEC, OCT ou
        UNS.
    """
    text = _COMMENT_RE.sub("", mif_path.read_text())
    m = CONTENT_RE.search(text)
    if not m:
        raise ValueError(f"{mif_path}: no CONTENT ... END; block found")
    # O save_content_from_memory_to_file do Quartus (ver dump_mem.tcl)
    # grava dados em BIN, então cada coluna usa a base do cabeçalho.
    address_base = _radix(mif_path, text, ADDRESS_RADIX_RE)
    base = _radix(mif_path, text, DATA_RADIX_RE)
    words: dict[int, int] = {}
    for statement in m.group(1).split(";"):
        words.update(
            _parse_mif_statement(statement.strip(), address_base, base)
        )
    return words


def words_to_bytes(words: dict[int, int]) -> dict[int, int]:
    """Transforma um mapa de palavras em mapa de bytes, little-endian.

    Parameters
    ----------
    words : dict of {int: int}
        Um dicionário {word_address: word_value}, como o devolvido por
        parse_mif_words (word_address é um índice de PALAVRA, não um
        endereço de byte).

    Returns
    -------
    dict of {int: int}
        Um dicionário {byte_address: byte_value}. Cada word_address
        corresponde a 4 entradas byte_address consecutivas
        (word_address*4 .. word_address*4+3), com o byte menos
        significativo primeiro.
    """
    out: dict[int, int] = {}
    for waddr, wval in words.items():
        base = waddr * 4
        for i in range(4):
            out[base + i] = (wval >> (8 * i)) & _BYTE_MASK
    return out


def compare_bytes(
    actual: dict[int, int],
    golden: dict[int, int],
    *,
    actual_label: str,
    golden_label: str,
) -> bool:
    """Compara um mapa de bytes em memória com os bytes golden.

    A diferença é impressa. É o núcleo comum de compare() (um dump JTAG
    lido de um .mif) e de um testbench de simulação que reconstrói a
    memória de dados a partir do barramento. Os dois produzem o mesmo
    mapa {byte_address: byte_value}, então usam a mesma lógica de
    comparação e impressão.

    Parameters
    ----------
    actual : dict of {int: int}
        {byte_address: byte_value}, relativo à memória de dados (ver a
        convenção de htif.word_offset), assim como golden.
    golden : dict of {int: int}
        {byte_address: expected_byte_value}. Só esses endereços são
        verificados, e os bytes a mais em actual que não estão em golden
        são ignorados.
    actual_label : str
        Nomeia de onde veio actual, para a mensagem OK/FAIL (por exemplo
        "add_ram.mif", ou o nome de um teste de simulação).
    golden_label : str
        Nomeia de onde veio golden (por exemplo "add.golden.json").

    Returns
    -------
    bool
        True se todo endereço de golden bate exatamente com actual,
        False caso contrário.
    """
    diffs: list[tuple[int, int, int | None]] = []
    for addr, expected in sorted(golden.items()):
        got = actual.get(addr)
        if got is None:
            diffs.append((addr, expected, None))
        elif got != expected:
            diffs.append((addr, expected, got))

    if not diffs:
        print(f"OK: {actual_label} matches {golden_label}")
        return True

    print(f"FAIL: {actual_label} differs from {golden_label}:")
    for addr, expected, got in diffs[:_MAX_DIFFS_SHOWN]:
        got_str = "missing" if got is None else f"0x{got:02X}"
        print(f"  0x{addr:08X}: expected 0x{expected:02X}, got {got_str}")
    if len(diffs) > _MAX_DIFFS_SHOWN:
        print(f"  ... and {len(diffs) - _MAX_DIFFS_SHOWN} more")
    return False


def load_golden(golden_json: Path) -> dict[int, int]:
    """Carrega um JSON golden em um {byte_address: expected_byte}.

    Parameters
    ----------
    golden_json : Path
        Caminho do JSON golden, um mapa {string hexadecimal do endereço
        de byte: valor de byte inteiro esperado}.

    Returns
    -------
    dict of {int: int}
        {byte_address: expected_byte_value}, com as chaves lidas como
        hexadecimal.
    """
    return {
        int(k, 16): int(v)
        for k, v in json.loads(golden_json.read_text()).items()
    }


def golden_word_offsets(golden_json: Path) -> list[int]:
    """Lista as palavras de dados que um golden verifica, como offsets.

    Uma memória de dados grande demais para o dump inteiro (a SDRAM) tem
    o dump feito só nessas palavras. Os offsets são relativos à base.

    Parameters
    ----------
    golden_json : Path
        Caminho do JSON golden, ver load_golden.

    Returns
    -------
    list of int
        Os offsets de palavra que contêm pelo menos um byte do golden,
        em ordem crescente.
    """
    return sorted({address // 4 for address in load_golden(golden_json)})


def compare(dump_mif: Path, golden_json: Path) -> bool:
    """Compara um dump de RAM com um JSON golden e imprime a diferença.

    Imprime OK/FAIL, com o detalhamento por endereço das 50 primeiras
    divergências em caso de falha.

    Parameters
    ----------
    dump_mif : Path
        Caminho de um .mif de dump de RAM (por exemplo, de
        ram_dump.dump_ram).
    golden_json : Path
        Caminho do JSON golden, um mapa {string hexadecimal do endereço
        de byte: valor de byte inteiro esperado}. Só os endereços
        listados ali são verificados, e os bytes a mais em dump_mif que
        não estão em golden_json são ignorados.

    Returns
    -------
    bool
        True se todo endereço de golden_json bate exatamente com o
        conteúdo de dump_mif, False caso contrário.
    """
    actual = words_to_bytes(parse_mif_words(dump_mif))
    golden = load_golden(golden_json)
    return compare_bytes(
        actual,
        golden,
        actual_label=dump_mif.name,
        golden_label=golden_json.name,
    )
