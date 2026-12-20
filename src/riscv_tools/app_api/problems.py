"""Reúne todos os problemas de uma plataforma, como o app os mostra."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from riscv_tools import board_check, memory_map
from riscv_tools.app_api.envelope import Problem
from riscv_tools.board_generate.core import GenerateRequest, generate
from riscv_tools.board_schema import Catalog
from riscv_tools.memory_map.core import peripheral_list
from riscv_tools.new_project.asic_design import load_design
from riscv_tools.new_project.spec import ASIC, SIMULATION
from riscv_tools.top_generator.asic import render_asic_top

_CODE = re.compile(r"^(?:ERROR \w+: )?([VG]-?[A-Z]?\d+)\b")
_PERIPHERAL = re.compile(r"\bperipheral (\w+)")
_FAILURES = (ValueError, OSError, KeyError, TypeError)


@dataclass(frozen=True)
class Checked:
    """Os achados de uma plataforma e os arquivos do topo da placa.

    Parameters
    ----------
    problems : tuple of Problem
        Todos os achados.
    files : Mapping of str to str
        O projeto de placa renderizado, vazio quando não foi.
    """

    problems: tuple[Problem, ...]
    files: Mapping[str, str] = field(default_factory=dict[str, str])

    @property
    def passed(self) -> bool:
        """Verdadeiro quando nenhum achado é erro."""
        return all(item.severity != "error" for item in self.problems)


def problem(message: str, severity: str = "error", code: str = "") -> Problem:
    """Monta um problema lendo a regra e o periférico que ele nomeia.

    Parameters
    ----------
    message : str
        A mensagem da regra.
    severity : str
        `error`, `warning` ou `note`.
    code : str
        O código da regra. Vazio o lê da mensagem.

    Returns
    -------
    Problem
        O problema.
    """
    found = _CODE.match(message)
    named = _PERIPHERAL.search(message)
    path = ("peripherals", named[1]) if named else ()
    return Problem(
        severity, message, code or (found[1] if found else "check"), path
    )


def _console_problems(loaded: Mapping[str, Any]) -> list[Problem]:
    """Confere que a plataforma de um projeto tem a UART do console."""
    boardless = (SIMULATION, ASIC)
    if not loaded.get("boards") and loaded.get("target") not in boardless:
        return []
    names = {str(item["name"]) for item in peripheral_list(dict(loaded))}
    if "UART" in names:
        return []
    console = loaded.get("console", "jtag")
    message = (
        f"the console {console} needs the peripheral UART; the board top "
        "does not elaborate and the programs do not compile without it"
    )
    return [Problem("error", message, "console", ("peripherals", "UART"))]


def _severity(item: memory_map.Mismatch) -> str:
    """Diz quão grave um desacordo do mapa é para o app.

    Um `config_pkg` atrasado em relação à plataforma é como toda mudança
    fica antes de ser gerada, então só gera aviso. O app a salva e gera
    depois.
    """
    stale = item.check == "config-pkg" and item.detail.startswith(
        "out of date"
    )
    return "warning" if stale else "error"


def _map_problems(platform: Path, root: Path) -> list[Problem]:
    """Confere o mapa e as regras de placa de uma plataforma."""
    loaded = memory_map.load_platform(platform)
    _, mismatches = memory_map.check_memory_map(platform, root)
    found = _console_problems(loaded)
    found += [problem(str(item), _severity(item)) for item in mismatches]
    return found + [
        problem(
            str(item), "error" if item.level == "E" else "warning", item.rule
        )
        for item in board_check.check_platform_file(platform, root)
    ]


def _render(platform: Path, root: Path) -> Checked:
    """Renderiza em memória os arquivos do mapa e o projeto de placa.

    Uma simulação não tem projeto de placa, e uma plataforma ASIC tem só
    o topo, renderizado para achar o que ele recusa.
    """
    memory_map.render_all(platform, root)
    target = memory_map.load_platform(platform).get("target")
    if target == SIMULATION:
        return Checked(())
    if target == ASIC:
        render_asic_top(load_design(root, platform).top)
        return Checked(())
    catalog = Catalog.for_root(root)
    done = generate(
        GenerateRequest(platform, None, catalog.boards, catalog.chips)
    )
    found = tuple(problem(text, "warning") for text in done.warnings)
    return Checked(found, done.files)


def check_platform(platform: Path, root: Path) -> Checked:
    """Confere uma plataforma como o `new-project` a construiria.

    Parameters
    ----------
    platform : Path
        O arquivo de plataforma.
    root : Path
        A raiz do workspace.

    Returns
    -------
    Checked
        Os achados. O projeto de placa só é renderizado quando o mapa e
        as regras de placa não têm erro.
    """
    try:
        found = Checked(tuple(_map_problems(platform, root)))
    except _FAILURES as error:
        parts = str(error).split("; ")
        return Checked(tuple(problem(part) for part in parts))
    if not found.passed:
        return found
    try:
        rendered = _render(platform, root)
    except _FAILURES as error:
        return Checked((*found.problems, problem(str(error))))
    return Checked((*found.problems, *rendered.problems), rendered.files)
