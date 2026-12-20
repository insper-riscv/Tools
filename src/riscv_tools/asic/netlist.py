"""Lê a netlist que o Yosys escreve em JSON.

São lidas duas netlists do mesmo projeto, a final e a anterior à
conversão das memórias em flip-flops, que mostra o que foi inferido como
memória.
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
    """Uma memória inferida dentro da lógica.

    Parameters
    ----------
    name : str
        Caminho da instância.
    words, width : int
        Seu formato.
    """

    name: str
    words: int
    width: int

    def as_json(self) -> dict[str, object]:
        """Escreve a memória como o relatório a escreve."""
        return {"name": self.name, "words": self.words, "width": self.width}


@dataclass(frozen=True)
class FlopBit:
    """Um bit de armazenamento.

    Parameters
    ----------
    signal : str
        Nome público da net que o bit aciona.
    reset : bool
        Se um reset foi reconhecido para o bit.
    init : bool
        Se a fonte dá um valor inicial ao bit.
    """

    signal: str
    reset: bool
    init: bool


def cells(netlist: dict[str, Any], top: str) -> Iterator[tuple[str, Any]]:
    """Percorre as células do top de uma netlist achatada."""
    module: dict[str, Any] = netlist["modules"][top]
    for name, cell in cast("dict[str, Any]", module["cells"]).items():
        if cell["type"] not in _NOT_CELLS:
            yield name, cell


def number(value: object) -> int:
    """Lê um número de parâmetro de célula, escrito em binário."""
    return value if isinstance(value, int) else int(str(value), 2)


def _generic(value: object) -> Value:
    """Lê um generic de caixa-preta, número binário ou texto."""
    if isinstance(value, int):
        return value
    text = str(value)
    if text and not text.strip("01"):
        return int(text, 2)
    # O Yosys acrescenta um espaço a uma string que parece binária.
    return text.removesuffix(" ")


def black_boxes(netlist: dict[str, Any], top: str) -> list[Key]:
    """Lista as instâncias que não são primitivas do Yosys."""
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
    "i_address": "addr_bits",
    "i_address_a": "addr_bits",
    "i_address_b": "addr_bits",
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
    """Devolve a largura que um generic exige de uma porta da macro."""
    # Numa célula de E/S todas as portas têm a largura do banco.
    if "width" in generics:
        return number(generics["width"]) if port in _PAD_PORTS else None
    generic = _PORT_WIDTHS.get(port, "")
    return number(generics[generic]) if generic in generics else None


def wrong_widths(netlist: dict[str, Any], top: str) -> list[str]:
    """Lista as portas de macro com largura diferente da do generic.

    Parameters
    ----------
    netlist : dict of {str: Any}
        A netlist.
    top : str
        O módulo do topo.

    Returns
    -------
    list of str
        Uma linha para cada porta ligada com outra largura.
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
    """Conta as células por tipo."""
    return Counter(str(cell["type"]) for _, cell in cells(netlist, top))


def named_cells(
    netlist: dict[str, Any], top: str, kinds: tuple[str, ...]
) -> list[str]:
    """Lista os nomes das células de alguns tipos."""
    return sorted(
        name for name, cell in cells(netlist, top) if cell["type"] in kinds
    )


def latches(netlist: dict[str, Any], top: str) -> list[str]:
    """Lista os latches."""
    return named_cells(netlist, top, _LATCHES)


def tristates(netlist: dict[str, Any], top: str) -> list[str]:
    """Lista os acionadores tri-state."""
    return named_cells(netlist, top, _TRISTATES)


def multipliers(netlist: dict[str, Any], top: str) -> int:
    """Conta os multiplicadores deixados para a biblioteca."""
    return len(named_cells(netlist, top, _MULTIPLIERS))


def memories(netlist: dict[str, Any], top: str) -> list[Memory]:
    """Lista as memórias inferidas na lógica."""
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
    """Lista os bits de uma net que têm valor inicial."""
    attributes = cast("dict[str, object]", net.get("attributes") or {})
    # O valor inicial começa no bit mais alto.
    values = str(attributes.get("init", ""))[::-1]
    return [
        bit
        for bit, value in zip(net["bits"], values, strict=False)
        if isinstance(bit, int) and value in "01"
    ]


def _nets(module: dict[str, Any]) -> tuple[dict[int, str], set[int]]:
    """Indexa o nome público e o valor inicial de cada bit."""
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
    """Diz se uma célula armazena bits."""
    return kind in _FLOPS or kind in _RESET_FLOPS or "DFF" in kind


def flop_bits(netlist: dict[str, Any], top: str) -> list[FlopBit]:
    """Lista todos os bits armazenados da netlist final.

    Parameters
    ----------
    netlist : dict of {str: Any}
        A netlist.
    top : str
        O módulo do topo.

    Returns
    -------
    list of FlopBit
        Um para cada bit de cada flip-flop.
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
