"""Read the netlist Yosys writes in JSON.

Two netlists of the same design are read: the one before the memories
are turned into flip-flops, which shows what was inferred as a memory,
and the final one.
"""

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, cast

from riscv_tools.asic.macros import Key, Value

_LATCHES = ("$dlatch", "$adlatch", "$dlatchsr", "$sr")
_TRISTATES = ("$tribuf", "$_TBUF_")
_MULTIPLIERS = ("$mul",)
_FLOPS = ("$ff", "$dff", "$dffe", "$dffsr", "$dffsre")
_RESET_FLOPS = (
    "$adff",
    "$adffe",
    "$sdff",
    "$sdffe",
    "$sdffce",
    "$aldff",
    "$aldffe",
    "$dffsr",
    "$dffsre",
)
_MEMORIES = ("$mem", "$mem_v2")
_NOT_CELLS = ("$scopeinfo",)


@dataclass(frozen=True)
class Memory:
    """A memory that was inferred inside the logic.

    Parameters
    ----------
    name : str
        Instance path.
    words, width : int
        Its shape.
    """

    name: str
    words: int
    width: int

    def as_json(self) -> dict[str, object]:
        """Write the memory as the report does."""
        return {"name": self.name, "words": self.words, "width": self.width}


@dataclass(frozen=True)
class FlopBit:
    """One bit of storage.

    Parameters
    ----------
    signal : str
        Public name of the net the bit drives.
    reset : bool
        Whether a reset was recognised for the bit.
    init : bool
        Whether the source gives the bit an initial value.
    """

    signal: str
    reset: bool
    init: bool


def cells(netlist: dict[str, Any], top: str) -> Iterator[tuple[str, Any]]:
    """Iterate the cells of the top of a flattened netlist."""
    module: dict[str, Any] = netlist["modules"][top]
    for name, cell in cast("dict[str, Any]", module["cells"]).items():
        if cell["type"] not in _NOT_CELLS:
            yield name, cell


def number(value: object) -> int:
    """Read a number of a cell parameter, written in binary."""
    return value if isinstance(value, int) else int(str(value), 2)


def _generic(value: object) -> Value:
    """Read a generic of a black box: a binary number or a string."""
    if isinstance(value, int):
        return value
    text = str(value)
    if text and not text.strip("01"):
        return int(text, 2)
    # O Yosys acrescenta um espaço a uma string que parece binária.
    return text.removesuffix(" ")


def black_boxes(netlist: dict[str, Any], top: str) -> list[Key]:
    """List the instances that are not primitives of Yosys."""
    found: list[Key] = []
    for _, cell in cells(netlist, top):
        kind = str(cell["type"])
        if kind.startswith("$") and not kind.startswith("$paramod"):
            continue
        generics = cast("dict[str, object]", cell.get("parameters") or {})
        listed = sorted((n, _generic(v)) for n, v in generics.items())
        found.append((kind, tuple(listed)))
    return found


# As portas de cada macro cuja largura vem de um generic.
_PORT_WIDTHS = {
    "i_address": "address_width",
    "i_address_a": "address_width",
    "i_address_b": "address_width",
    "i_data": "data_width",
    "i_data_a": "data_width",
    "i_data_b": "data_width",
    "o_q": "data_width",
    "o_q_a": "data_width",
    "o_q_b": "data_width",
    "i_byteena": "byte_lanes",
}
_PAD_PORTS = ("io_pad", "i_data", "i_enable", "o_data")


def _expected(generics: dict[str, object], port: str) -> int | None:
    """Give the width a port of a macro must have, if a generic says."""
    # Numa célula de E/S todas as portas têm a largura do banco.
    if "width" in generics:
        return number(generics["width"]) if port in _PAD_PORTS else None
    generic = _PORT_WIDTHS.get(port, "")
    return number(generics[generic]) if generic in generics else None


def wrong_widths(netlist: dict[str, Any], top: str) -> list[str]:
    """List the ports of a macro whose width is not its generic's.

    Parameters
    ----------
    netlist : dict of {str: Any}
        The netlist.
    top : str
        The top module.

    Returns
    -------
    list of str
        One line for each port that is connected with another width.
    """
    found: list[str] = []
    for name, cell in cells(netlist, top):
        if str(cell["type"]).startswith("$"):
            continue
        generics = cast("dict[str, object]", cell.get("parameters") or {})
        ports = cast("dict[str, list[Any]]", cell["connections"])
        sizes = [
            (port, len(bits), _expected(generics, port))
            for port, bits in ports.items()
        ]
        found += [
            f"{name}.{port} has {size} bits, not {wanted}"
            for port, size, wanted in sizes
            if wanted is not None and size != wanted
        ]
    return found


def count_types(netlist: dict[str, Any], top: str) -> Counter[str]:
    """Count the cells by type."""
    return Counter(str(cell["type"]) for _, cell in cells(netlist, top))


def named_cells(
    netlist: dict[str, Any], top: str, kinds: tuple[str, ...]
) -> list[str]:
    """List the names of the cells of some types."""
    return sorted(
        name for name, cell in cells(netlist, top) if cell["type"] in kinds
    )


def latches(netlist: dict[str, Any], top: str) -> list[str]:
    """List the latches."""
    return named_cells(netlist, top, _LATCHES)


def tristates(netlist: dict[str, Any], top: str) -> list[str]:
    """List the tri-state drivers."""
    return named_cells(netlist, top, _TRISTATES)


def multipliers(netlist: dict[str, Any], top: str) -> int:
    """Count the multipliers left to the library."""
    return len(named_cells(netlist, top, _MULTIPLIERS))


def memories(netlist: dict[str, Any], top: str) -> list[Memory]:
    """List the memories inferred in the logic."""
    return [
        Memory(
            name,
            number(cell["parameters"]["SIZE"]),
            number(cell["parameters"]["WIDTH"]),
        )
        for name, cell in cells(netlist, top)
        if cell["type"] in _MEMORIES
    ]


def _initial_bits(net: dict[str, Any]) -> list[int]:
    """List the bits of a net that have an initial value."""
    attributes = cast("dict[str, object]", net.get("attributes") or {})
    # O valor inicial começa no bit mais alto.
    values = str(attributes.get("init", ""))[::-1]
    return [
        bit
        for bit, value in zip(net["bits"], values, strict=False)
        if isinstance(bit, int) and value in "01"
    ]


def _nets(module: dict[str, Any]) -> tuple[dict[int, str], set[int]]:
    """Index the public name and the initial value of every bit."""
    names: dict[int, str] = {}
    initial: set[int] = set()
    listed = cast("dict[str, Any]", module["netnames"])
    ordered = sorted(listed.items(), key=lambda item: item[1]["hide_name"])
    for name, net in ordered:
        for bit in net["bits"]:
            names.setdefault(bit, name)
        initial.update(_initial_bits(net))
    return names, initial


def _is_flop(kind: str) -> bool:
    """Tell whether a cell stores bits."""
    return kind in _FLOPS or kind in _RESET_FLOPS or "DFF" in kind


def flop_bits(netlist: dict[str, Any], top: str) -> list[FlopBit]:
    """List every bit of storage of the final netlist.

    Parameters
    ----------
    netlist : dict of {str: Any}
        The netlist.
    top : str
        The top module.

    Returns
    -------
    list of FlopBit
        One for each bit of each flip-flop.
    """
    names, initial = _nets(netlist["modules"][top])
    found: list[FlopBit] = []
    for name, cell in cells(netlist, top):
        kind = str(cell["type"])
        if not _is_flop(kind):
            continue
        reset = kind in _RESET_FLOPS
        found += [
            FlopBit(names.get(bit, name), reset, bit in initial)
            for bit in cell["connections"]["Q"]
            if isinstance(bit, int)
        ]
    return found
