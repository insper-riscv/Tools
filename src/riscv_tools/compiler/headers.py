"""Per-test header conventions, read from comments in a .c/.S source.

    // RV32_EXT: M,A           extensions added to the rv32i base //
    RV32_TEST_KIND: unit    (default) PASS/FAIL by tohost only //
    RV32_TEST_KIND: memory  also compares data memory with a golden JSON
    // RV32_TIMEOUT_S: 5       seconds to wait for tohost

The extensions may come in any order; they are normalized with
isa.canonical_order. Without a timeout header the project's default
timeout applies.
"""

import re
from typing import Any

from riscv_tools.extensions import TABLE

# As extensões `S*` com hardware, que um cabeçalho de teste pode citar.
_SUPERVISOR = frozenset(
    e.name.upper()
    for e in TABLE.extensions
    if e.name.startswith("S") and not e.planned
)
EXT_RE = re.compile(r"^\s*//\s*RV32_EXT:\s*(.+?)\s*$", re.MULTILINE)
KIND_RE = re.compile(
    r"^\s*//\s*RV32_TEST_KIND:\s*(unit|memory)\s*$", re.MULTILINE
)
TIMEOUT_RE = re.compile(
    r"^\s*//\s*RV32_TIMEOUT_S:\s*([0-9.]+)\s*$", re.MULTILINE
)


def canonical_march(isa_cfg: dict[str, Any], ext_csv: str) -> str:
    """Build a normalized `-march=` string from a `RV32_EXT` header.

    Parameters
    ----------
    isa_cfg : dict of {str: Any}
        The project's `isa:` config section: needs `base` (the
        always-implied base ISA letter, e.g. "i") and
        `canonical_order` (the extension-letter order to sort by).
    ext_csv : str
        The raw, comma-separated extension list from a test's `//
        RV32_EXT:` header (e.g. "M,A"), or "" if the test has no such
        header.

    Returns
    -------
    str
        The full march string, e.g. "rv32ima" or "rv32im_zicsr".
        Extension order in ext_csv doesn't affect the result; "M,A" and
        "A,M" both produce the same string, per canonical_order.

    Raises
    ------
    ValueError
        ext_csv names a letter not present in
        isa_cfg["canonical_order"] or an `S*` extension that the
        core does not have.
    """
    base = "rv32" + isa_cfg["base"]
    if not ext_csv:
        return base
    order = isa_cfg["canonical_order"]
    names = {e.strip().upper() for e in ext_csv.split(",") if e.strip()}
    # Multi-letter extensions start with Z or S and come after the
    # single-letter ones, each preceded by "_", the Z ones first and
    # each group in alphabetical order.
    multi = {n for n in names if len(n) > 1 and n[0] == "Z"}
    multi |= names & _SUPERVISOR
    letters = names - multi
    unknown = letters - set(order)
    if unknown:
        raise ValueError(
            f"Unknown extension(s) {sorted(unknown)}; add them to "
            f"isa.canonical_order in config.yaml"
        )
    sorted_ext = "".join(
        letter for letter in order if letter in letters
    ).lower()
    ordered = sorted(multi, key=lambda name: (name[0] != "Z", name))
    sorted_multi = "".join(f"_{name.lower()}" for name in ordered)
    return base + sorted_ext + sorted_multi


def header_timeout_s(text: str) -> float | None:
    """Read the `RV32_TIMEOUT_S` header of a test source.

    Parameters
    ----------
    text : str
        The full source file contents.

    Returns
    -------
    float or None
        The seconds of the header, or None without one.
    """
    match = TIMEOUT_RE.search(text)
    return float(match.group(1)) if match else None


def parse_header(
    isa_cfg: dict[str, Any], default_timeout_seconds: float, text: str
) -> tuple[str, str, float]:
    """Resolve a test source's header comments to build/run values.

    Reads `RV32_EXT`/`RV32_TEST_KIND`/`RV32_TIMEOUT_S` header comments.

    Parameters
    ----------
    isa_cfg : dict of {str: Any}
        The project's `isa:` config section: passed straight through
        to canonical_march.
    default_timeout_seconds : float
        Timeout to use when the source has no `// RV32_TIMEOUT_S:`
        header (normally cfg["quartus"]["default_timeout_seconds"]).
    text : str
        The full source file contents to search for header comments.

    Returns
    -------
    tuple of (str, str, float)
        A (march, kind, timeout_s) tuple: the normalized `-march=`
        string (see canonical_march), the test kind ("unit" or
        "memory", "unit" if the header is absent), and the timeout in
        seconds (default_timeout_seconds if the header is absent).
    """
    ext_match = EXT_RE.search(text)
    ext_csv = ext_match.group(1) if ext_match else ""
    kind_match = KIND_RE.search(text)
    kind = kind_match.group(1) if kind_match else "unit"
    own_timeout = header_timeout_s(text)
    timeout_s = (
        float(default_timeout_seconds) if own_timeout is None else own_timeout
    )
    march = canonical_march(isa_cfg, ext_csv)
    return march, kind, timeout_s
