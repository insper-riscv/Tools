"""Compare a RAM dump against a golden JSON of expected byte values.

The RAM dump is a .mif, one 32-bit word per line. Used for
RV32_TEST_KIND: memory tests, where the PASS/FAIL result alone isn't
enough to prove the test did the right thing, e.g. it wrote the
right values to memory, not just that it reached RV32_PASS().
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
# Quartus' own .mif radix names, mapped to Python's int() base.
_RADIX_TO_BASE = {"BIN": 2, "HEX": 16, "DEC": 10, "OCT": 8, "UNS": 10}
# How many individual byte diffs compare() prints before truncating,
# more than this and the output stops being useful anyway.
_MAX_DIFFS_SHOWN = 50
_BYTE_MASK = 0xFF


def _parse_mif_statement(
    statement: str, address_base: int, base: int
) -> dict[int, int]:
    """Parse one CONTENT statement, without its `;`.

    Parameters
    ----------
    statement : str
        `ADDR : V0 V1` or `[START..END] : V0 V1`.
    address_base : int
        Numeric base of the addresses.
    base : int
        Numeric base of the values.

    Returns
    -------
    dict of {int: int}
        The {word_address: word_value} entries, empty when the
        statement is neither form. Several values go to consecutive
        addresses, and repeat to fill a range.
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
    """Read a radix of the header as a base, HEX when it is absent."""
    found = pattern.search(text)
    radix = found.group(1).upper() if found else "HEX"
    if radix not in _RADIX_TO_BASE:
        kind = pattern.pattern.split("\\")[0]
        raise ValueError(f"{mif_path}: unsupported {kind} {radix!r}")
    return _RADIX_TO_BASE[radix]


def parse_mif_words(mif_path: Path) -> dict[int, int]:
    """Parse a .mif's CONTENT BEGIN...END; block into a word map.

    Handles address lines (`ADDR : V0 V1;`) and Quartus'
    address-range lines (`[START..END] : VALUE;`, used to fill unused
    depth), as produced by mem_edit.dump/ram_dump.dump_ram.

    Parameters
    ----------
    mif_path : Path
        Path to the .mif to parse.

    Returns
    -------
    dict of {int: int}
        A {word_address: word_value} dict, one entry per word address
        covered by the file's CONTENT block (single lines and
        expanded ranges alike).

    Raises
    ------
    ValueError
        mif_path has no CONTENT ... END; block, or its ADDRESS_RADIX or
        DATA_RADIX (default HEX) isn't one of BIN, HEX, DEC, OCT, UNS.
    """
    text = _COMMENT_RE.sub("", mif_path.read_text())
    m = CONTENT_RE.search(text)
    if not m:
        raise ValueError(f"{mif_path}: no CONTENT ... END; block found")
    # Quartus' save_content_from_memory_to_file (see dump_mem.tcl)
    # emits BIN data, so each column takes the base of the header.
    address_base = _radix(mif_path, text, ADDRESS_RADIX_RE)
    base = _radix(mif_path, text, DATA_RADIX_RE)
    words: dict[int, int] = {}
    for statement in m.group(1).split(";"):
        words.update(
            _parse_mif_statement(statement.strip(), address_base, base)
        )
    return words


def words_to_bytes(words: dict[int, int]) -> dict[int, int]:
    """Expand a word map into a byte map, little-endian.

    Parameters
    ----------
    words : dict of {int: int}
        A {word_address: word_value} dict, as returned by
        parse_mif_words (word_address is a WORD index, not a byte
        address).

    Returns
    -------
    dict of {int: int}
        A {byte_address: byte_value} dict; each word_address maps to
        4 consecutive byte_address entries (word_address*4 ..
        word_address*4+3), least-significant byte first.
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
    """Compare an in-memory byte map against golden bytes.

    The diff is printed. This is the shared core of compare() (a JTAG
    dump parsed from a .mif) and of a simulation testbench that rebuilds
    data memory from the bus: both produce the same {byte_address:
    byte_value} map, so both use the same diff and print logic.

    Parameters
    ----------
    actual : dict of {int: int}
        {byte_address: byte_value}, data memory-relative (see
        htif.word_offset's convention), same as golden.
    golden : dict of {int: int}
        {byte_address: expected_byte_value}; only these addresses are
        checked; extra bytes in actual that aren't in golden are
        ignored.
    actual_label : str
        Names what actual came from, for the OK/FAIL message (e.g.
        "add_ram.mif", or a sim test's own name).
    golden_label : str
        Names what golden came from (e.g. "add.golden.json").

    Returns
    -------
    bool
        True if every address in golden matches actual exactly, False
        otherwise.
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
    """Load a golden JSON into a {byte_address: expected_byte} dict.

    Parameters
    ----------
    golden_json : Path
        Path to the golden JSON, a {hex byte address string: expected
        int byte value} map.

    Returns
    -------
    dict of {int: int}
        {byte_address: expected_byte_value}, keys parsed as hex.
    """
    return {
        int(k, 16): int(v)
        for k, v in json.loads(golden_json.read_text()).items()
    }


def golden_word_offsets(golden_json: Path) -> list[int]:
    """List the data words a golden checks, as offsets from the base.

    A data memory too big to dump whole (the SDRAM) is dumped only at
    these words.

    Parameters
    ----------
    golden_json : Path
        Path to the golden JSON, see load_golden.

    Returns
    -------
    list of int
        The word offsets that hold at least one byte of the golden,
        ascending.
    """
    return sorted({address // 4 for address in load_golden(golden_json)})


def compare(dump_mif: Path, golden_json: Path) -> bool:
    """Compare a RAM dump against a golden JSON and print the diff.

    Prints OK/FAIL, with a per-address breakdown of the first 50
    mismatches on failure.

    Parameters
    ----------
    dump_mif : Path
        Path to a RAM dump .mif (e.g. from ram_dump.dump_ram).
    golden_json : Path
        Path to the golden JSON, a {hex byte address string: expected
        int byte value} map. Only the addresses listed here are
        checked; extra bytes in dump_mif that aren't in golden_json
        are ignored.

    Returns
    -------
    bool
        True if every address in golden_json matches dump_mif's
        content exactly, False otherwise.
    """
    actual = words_to_bytes(parse_mif_words(dump_mif))
    golden = load_golden(golden_json)
    return compare_bytes(
        actual,
        golden,
        actual_label=dump_mif.name,
        golden_label=golden_json.name,
    )
