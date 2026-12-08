"""Run the synthesis of an ASIC design in Yosys with the GHDL plugin."""

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.process import NO_LIMIT, allow_only, run_tool

_PROBLEMS = re.compile(r"Found and reported (\d+) problems")
_RESIZED = re.compile(r"Resizing cell port (\S+) from (\d+) bits to (\d+)")
# As caixas-pretas parametrizadas das macros.
_MACROS = Path(__file__).with_name("macros.v")
_NETLISTS = ("netlist.json", "netlist.v")
_MACRO_NAMES = ("rom_1r", "sram_1rw", "sram_2rw", "io_pad_bidir")
# Um nome que não muda de sentido dentro de um comando do Yosys.
_SAFE = re.compile(r"[\w./+-]+")


@dataclass(frozen=True)
class Synthesis:
    """The result of a synthesis.

    Parameters
    ----------
    log : str
        Everything Yosys printed.
    memories : dict of {str: Any} or None
        The netlist with the memories still whole.
    netlist : dict of {str: Any} or None
        The final netlist; None, like `memories`, when Yosys failed.
    problems : int
        What `check` of Yosys reported.
    resized : tuple of str
        The ports of instances whose width Yosys changed.
    """

    log: str
    memories: dict[str, Any] | None
    netlist: dict[str, Any] | None
    problems: int
    resized: tuple[str, ...] = ()


def script(sources: tuple[str, ...], top: str) -> str:
    """Write the commands of the synthesis.

    Parameters
    ----------
    sources : tuple of str
        The VHDL files, in analysis order.
    top : str
        The entity.

    Returns
    -------
    str
        The commands; the netlists are written to the current folder
        of `$OUT`, replaced by the caller.

    Raises
    ------
    ValueError
        If a name could change the meaning of a command.
    """
    unsafe = [n for n in (*sources, top) if not _SAFE.fullmatch(n)]
    if unsafe:
        raise ValueError(f"unsafe file or unit names: {unsafe}")
    removed = " ".join(f"={name}" for name in _MACRO_NAMES)
    return "; ".join(
        (
            f"ghdl --std=08 {' '.join(sources)} -e {top}",
            # Os módulos que o GHDL criou têm larguras fixas: ver
            # macros.v.
            f"delete {removed}",
            "read_verilog -lib $OUT/macros.v",
            f"hierarchy -check -top {top}",
            "proc",
            "flatten",
            # As asserções do VHDL são da simulação, não da netlist.
            "chformal -remove",
            "opt",
            "memory_dff",
            "memory_collect",
            "opt_clean",
            "write_json $OUT/memories.json",
            "memory_map",
            "opt",
            "opt_clean",
            "check",
            "write_json $OUT/netlist.json",
            "write_verilog $OUT/netlist.v",
        )
    )


def synthesize(
    root: Path, sources: tuple[str, ...], top: str, out: Path
) -> Synthesis:
    """Synthesize the design and keep the netlist in `out`.

    Parameters
    ----------
    root : Path
        The workspace root, which the sources are relative to.
    sources : tuple of str
        The VHDL files.
    top : str
        The entity.
    out : Path
        Folder that receives `netlist.v`, `netlist.json` and
        `yosys.log`.

    Returns
    -------
    Synthesis
        The result.

    Raises
    ------
    ValueError
        If Yosys is not installed or a name is unsafe.
    """
    yosys = shutil.which("yosys")
    if yosys is None:
        raise ValueError("yosys (with the ghdl plugin) is not installed")
    out.mkdir(parents=True, exist_ok=True)
    # Uma síntese que falha não deixa a netlist de uma anterior.
    for name in _NETLISTS:
        (out / name).unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="asic-") as work:
        shutil.copyfile(_MACROS, Path(work) / "macros.v")
        commands = script(sources, top).replace("$OUT", work)
        done = run_tool(
            [yosys, "-m", "ghdl", "-Q", "-T", "-p", commands],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
            allowed=allow_only(yosys),
            timeout=NO_LIMIT,
        )
        log = done.stdout + done.stderr
        (out / "yosys.log").write_text(log, encoding="utf-8")
        found = _PROBLEMS.findall(log)
        problems = int(found[-1]) if found else 0
        resized = tuple(
            f"{port} from {old} to {new} bits"
            for port, old, new in _RESIZED.findall(log)
        )
        if done.returncode:
            return Synthesis(log, None, None, problems, resized)
        for name in _NETLISTS:
            shutil.copyfile(Path(work) / name, out / name)
        read = [
            json.loads((Path(work) / name).read_text(encoding="utf-8"))
            for name in ("memories.json", "netlist.json")
        ]
    return Synthesis(log, read[0], read[1], problems, resized)
