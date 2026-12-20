"""Escolhe uma janela livre para um periférico com `base: auto`."""

from typing import Any, cast

from riscv_tools.memory_map import evaluate

AUTO = "auto"
_FIRST = 0x80000000
_SPAN = 0x10000000
# Janela reservada a um bloco sem tamanho escrito: sobra para os
# registradores dos kinds do `Peripherals`.
_DEFAULT_WINDOW = 256
_SMALLEST = 16
# Os blocos de endereço convencional, onde `auto` os deixa se couberem.
_USUAL = {"CLINT": 0xE0000000, "PLIC": 0xF0000000}


def window_of(block: dict[str, Any]) -> int:
    """Dá a janela que um bloco ocupa, sempre uma potência de dois.

    Parameters
    ----------
    block : dict of {str: Any}
        Um bloco de `peripherals`, como JSON.

    Returns
    -------
    int
        A janela em bytes, nunca menor que o tamanho escrito.
    """
    written = block.get("size")
    size = _DEFAULT_WINDOW if written is None else int(evaluate(written))
    window = _SMALLEST
    while window < size:
        window *= 2
    return window


def _taken(peripherals: dict[str, Any]) -> list[tuple[int, int]]:
    """Lista as faixas que os blocos com endereço ocupam."""
    found: list[tuple[int, int]] = []
    for raw in peripherals.values():
        block = cast("dict[str, Any]", raw)
        base = block.get("base")
        if base in (None, AUTO):
            continue
        start = int(evaluate(base))
        found.append((start, start + window_of(block)))
    return found


def free_base(
    peripherals: dict[str, Any], block: dict[str, Any], name: str = ""
) -> str:
    """Acha a primeira janela livre e alinhada.

    Parameters
    ----------
    peripherals : dict of {str: Any}
        O `peripherals` da plataforma, como JSON.
    block : dict of {str: Any}
        O bloco que precisa de um endereço.
    name : str, optional
        A chave do bloco. `CLINT` e `PLIC` ficam no endereço usual
        quando ele está livre.

    Returns
    -------
    str
        O endereço como texto `0x`.

    Raises
    ------
    ValueError
        Se a região dos periféricos está cheia.
    """
    window = window_of(block)
    taken = _taken(peripherals)
    starts: list[int] = [_USUAL[name]] if name in _USUAL else []
    for start in (*starts, *range(_FIRST + window, _FIRST + _SPAN, window)):
        if start % window == 0 and all(
            start + window <= low or start >= high for low, high in taken
        ):
            return f"0x{start:08X}"
    raise ValueError("no free window for the peripheral")


def place_automatic(
    peripherals: dict[str, Any], sizes: dict[str, int]
) -> dict[str, str]:
    """Dá um endereço a cada bloco escrito com `base: auto`.

    Parameters
    ----------
    peripherals : dict of {str: Any}
        O `peripherals` da plataforma, como JSON.
    sizes : dict of {str: int}
        Os bytes que cada bloco ocupa, como o carregador os vê. A
        maioria dos tipos não escreve o seu `size`.

    Returns
    -------
    dict of {str: str}
        O endereço de cada bloco que tinha `auto`.

    Raises
    ------
    ValueError
        Se a região dos periféricos está cheia.
    """
    blocks: dict[str, Any] = {
        name: cast("dict[str, Any]", block)
        | ({"size": sizes[name]} if sizes.get(name) else {})
        for name, block in peripherals.items()
    }
    placed: dict[str, str] = {}
    for name, block in blocks.items():
        if block.get("base") == AUTO:
            placed[name] = free_base(blocks, block, name)
            blocks[name] = block | {"base": placed[name]}
    return placed
