"""Choose a free window for a peripheral written with `base: auto`."""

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
    """Give the window a block takes: a power of two.

    Parameters
    ----------
    block : dict of {str: Any}
        A block of `peripherals`, as JSON.

    Returns
    -------
    int
        The window in bytes, never less than the written size.
    """
    written = block.get("size")
    size = _DEFAULT_WINDOW if written is None else int(evaluate(written))
    window = _SMALLEST
    while window < size:
        window *= 2
    return window


def _taken(peripherals: dict[str, Any]) -> list[tuple[int, int]]:
    """List the ranges the blocks with an address take."""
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
    """Find the first free and aligned window.

    Parameters
    ----------
    peripherals : dict of {str: Any}
        The `peripherals` of the platform, as JSON.
    block : dict of {str: Any}
        The block that needs an address.
    name : str, optional
        The key of the block: `CLINT` and `PLIC` keep their usual
        address when it is free.

    Returns
    -------
    str
        The address as a `0x` text.

    Raises
    ------
    ValueError
        If the region of the peripherals is full.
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
    """Give an address to every block written with `base: auto`.

    Parameters
    ----------
    peripherals : dict of {str: Any}
        The `peripherals` of the platform, as JSON.
    sizes : dict of {str: int}
        The bytes each block takes, as the loader sees it: most kinds
        do not write their `size`.

    Returns
    -------
    dict of {str: str}
        The address of each block that had `auto`.

    Raises
    ------
    ValueError
        If the region of the peripherals is full.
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
