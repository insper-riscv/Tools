"""Põe no Spike de depuração o CLINT da plataforma.

O `--disable-dtb` deixa o Spike sem dispositivo algum, e um programa com
temporizador não anda. Com a árvore de dispositivos o Spike cria o
CLINT, no endereço que ela disser, mas grava também uma ROM de partida
em `0x1000`, que não convive com uma memória ali.
"""

import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from riscv_tools.process import NO_LIMIT, allow_only, run_tool

#: A ROM de partida do Spike, que só existe com a árvore.
BOOT_ROM = (0x1000, 0x2000)
# Um nó sem nós dentro, como o dos dispositivos do `soc`.
_NODE = r"\n[ \t]*{name}@[0-9a-f]+ \{{[^{{}}]*\}};\n"


def covers_boot_rom(regions: Sequence[tuple[int, int]]) -> bool:
    """Diz se alguma memória toma o lugar da ROM de partida do Spike.

    Parameters
    ----------
    regions : sequence of (int, int)
        A base e o tamanho de cada memória.

    Returns
    -------
    bool
        Verdadeiro quando o Spike recusaria a árvore.
    """
    low, high = BOOT_ROM
    return any(base < high and base + size > low for base, size in regions)


def move_clint(dts: str, base: int, size: int) -> str:
    """Deixa na árvore só o CLINT, no endereço da plataforma.

    Parameters
    ----------
    dts : str
        A árvore que o `spike --dump-dts` imprime.
    base : int
        O endereço do CLINT.
    size : int
        O tamanho da janela dele.

    Returns
    -------
    str
        A árvore sem o PLIC e a UART do Spike, que a plataforma não tem
        nesses endereços.

    Raises
    ------
    ValueError
        A árvore não tem um CLINT.
    """
    for name in ("plic", "ns16550"):
        dts = re.sub(_NODE.format(name=name), "\n", dts)
    found = re.search(_NODE.format(name="clint"), dts)
    if found is None:
        raise ValueError("the device tree of Spike has no CLINT")
    cells = (base >> 32, base & 0xFFFFFFFF, size >> 32, size & 0xFFFFFFFF)
    reg = " ".join(f"{cell:#x}" for cell in cells)
    node = re.sub(r"clint@[0-9a-f]+", f"clint@{base:x}", found.group(0))
    node = re.sub(r"reg = <[^>]*>;", f"reg = <{reg}>;", node)
    return dts[: found.start()] + node + dts[found.end() :]


def write_dtb(
    command: list[str], clint: tuple[int, int], out_dir: Path
) -> Path:
    """Grava a árvore do Spike com o CLINT da plataforma.

    Parameters
    ----------
    command : list of str
        O Spike com `--isa`, `--priv`, `-m` e o programa da sessão.
    clint : tuple of (int, int)
        A base e o tamanho do CLINT.
    out_dir : Path
        A pasta da sessão.

    Returns
    -------
    Path
        O arquivo `.dtb`, para o `--dtb`.

    Raises
    ------
    RuntimeError
        O Spike ou o `dtc` saiu com erro.
    ValueError
        A árvore não tem um CLINT.
    """
    spike = command[0]
    dumped = _captured([spike, "--dump-dts", *command[1:]], allow_only(spike))
    source = out_dir / "clint.dts"
    source.write_text(move_clint(dumped, *clint), encoding="utf-8")
    blob = out_dir / "clint.dtb"
    _captured(
        ["dtc", "-q", "-O", "dtb", "-o", str(blob), str(source)], ("dtc",)
    )
    return blob


def _captured(command: list[str], allowed: tuple[str, ...]) -> str:
    """Roda uma ferramenta da árvore e devolve o que ela imprime."""
    try:
        done = run_tool(
            command,
            allowed=allowed,
            check=True,
            capture_output=True,
            text=True,
            timeout=NO_LIMIT,
        )
    except subprocess.CalledProcessError as error:
        name = Path(command[0]).name
        raise RuntimeError(f"{name} failed: {error.stderr.strip()}") from error
    return done.stdout
