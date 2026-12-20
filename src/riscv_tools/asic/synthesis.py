"""Roda a síntese de um projeto ASIC no Yosys com o plugin do GHDL."""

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
    """O resultado de uma síntese.

    Parameters
    ----------
    log : str
        Tudo o que o Yosys imprimiu.
    memories : dict of {str: Any} or None
        A netlist com as memórias ainda inteiras.
    netlist : dict of {str: Any} or None
        A netlist final. É None, como `memories`, quando o Yosys falha.
    problems : int
        O que o `check` do Yosys relatou.
    resized : tuple of str
        As portas de instâncias cuja largura o Yosys mudou.
    """

    log: str
    memories: dict[str, Any] | None
    netlist: dict[str, Any] | None
    problems: int
    resized: tuple[str, ...] = ()


def script(sources: tuple[str, ...], top: str) -> str:
    """Escreve os comandos da síntese.

    Parameters
    ----------
    sources : tuple of str
        Os arquivos VHDL, na ordem de análise.
    top : str
        A entidade.

    Returns
    -------
    str
        Os comandos. As netlists são escritas na pasta `$OUT`, que o
        chamador substitui.

    Raises
    ------
    ValueError
        Se um nome puder mudar o sentido de um comando.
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
    """Sintetiza o projeto e guarda a netlist em `out`.

    Parameters
    ----------
    root : Path
        A raiz do workspace, a que as fontes são relativas.
    sources : tuple of str
        Os arquivos VHDL.
    top : str
        A entidade.
    out : Path
        Pasta que recebe `netlist.v`, `netlist.json` e `yosys.log`.

    Returns
    -------
    Synthesis
        O resultado.

    Raises
    ------
    ValueError
        Se o Yosys não estiver instalado ou um nome não for seguro.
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
