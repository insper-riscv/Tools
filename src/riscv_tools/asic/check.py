"""Confere se a netlist de um projeto ASIC pode ir para uma biblioteca.

A checagem é estrutural. Não admite fonte de fabricante, latch nem
tri-state, exige como caixas-pretas as macros declaradas e apenas elas,
cada porta com a largura que os generics dizem e nenhuma memória grande
feita de lógica. Ela não simula, e o comportamento é conferido rodando
programas no top com os modelos das macros (`riscv-tools sim`).
"""

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_tools.asic import netlist
from riscv_tools.asic.generate import design_sources, map_package
from riscv_tools.asic.macros import Key, Macro, declared_macros, grouped
from riscv_tools.asic.synthesis import Synthesis, synthesize
from riscv_tools.new_project.asic_design import AsicDesign
from riscv_tools.top_generator.asic import render_asic_top

# Memória inferida acima deste tamanho deveria ser uma macro.
MAX_INFERRED_BITS = 2048
_COMMENT = re.compile(r"--[^\n]*")
_VENDOR_LIBRARY = re.compile(
    r"^\s*(?:library|use)\s+(altera\w*|lpm|cyclone\w*)\b",
    re.IGNORECASE | re.MULTILINE,
)
_VENDOR_CELL = re.compile(
    r"\b(altsyncram|sld_virtual_jtag|altera_pll|altpll|altddio\w*)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Finding:
    """Algo que a checagem encontrou.

    Parameters
    ----------
    code : str
        `vendor_source`, `stale_top`, `missing_source`, `synthesis`,
        `latch`, `tristate`, `missing_macro`, `unexpected_black_box`,
        `port_width`, `inferred_memory` ou `netlist`.
    message : str
        O que foi encontrado.
    severity : str
        `error` ou `warning`.
    """

    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class CheckResult:
    """O relatório de uma checagem.

    Parameters
    ----------
    findings : tuple of Finding
        O que foi encontrado.
    data : dict of {str: Any}
        Os números do relatório.
    """

    findings: tuple[Finding, ...]
    data: dict[str, Any]

    @property
    def passed(self) -> bool:
        """True quando nenhum achado é um erro."""
        return all(item.severity != "error" for item in self.findings)


def vendor_findings(root: Path, sources: Iterable[str]) -> list[Finding]:
    """Recusa uma fonte que só um fabricante de FPGA consegue gerar.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    sources : iterable of str
        Os arquivos do projeto.

    Returns
    -------
    list of Finding
        Um para cada fonte de fabricante, ou seja, que está numa pasta
        `altera`, usa uma biblioteca dele ou instancia uma megafunção
        dele.
    """
    found: list[Finding] = []
    for name in sources:
        text = (root / name).read_text(encoding="utf-8", errors="replace")
        code = _COMMENT.sub("", text)
        used = _VENDOR_LIBRARY.search(code) or _VENDOR_CELL.search(code)
        if "altera" in Path(name).parts:
            found.append(Finding("vendor_source", f"{name}: vendor folder"))
        elif used:
            message = f"{name}: uses {used[1]}"
            found.append(Finding("vendor_source", message))
    return found


def _describe(item: Key) -> str:
    """Escreve uma macro e seus generics."""
    name, generics = item
    listed = ", ".join(f"{k}={v}" for k, v in generics)
    return f"{name}({listed})"


def macro_findings(
    declared: tuple[Macro, ...], found: list[Key]
) -> list[Finding]:
    """Compara as caixas-pretas da netlist com as declaradas.

    Parameters
    ----------
    declared : tuple of Macro
        O que a plataforma pede.
    found : list of Key
        As caixas-pretas da netlist.

    Returns
    -------
    list of Finding
        Um para cada macro ausente e para cada caixa-preta não
        declarada.
    """
    wanted: Counter[Key] = Counter(
        {(m.name, m.generics): m.instances for m in declared}
    )
    present = Counter(found)
    missing = [
        Finding("missing_macro", f"{count} x {_describe(item)} is not there")
        for item, count in (wanted - present).items()
    ]
    return missing + [
        Finding(
            "unexpected_black_box",
            f"{count} x {_describe(item)} is not declared",
        )
        for item, count in (present - wanted).items()
    ]


def init_values(bits: list[netlist.FlopBit]) -> dict[str, Any]:
    """Separa os bits armazenados pelo que lhes dá valor na partida.

    Parameters
    ----------
    bits : list of FlopBit
        Todos os bits armazenados.

    Returns
    -------
    dict of {str: Any}
        `reset_covered`, `power_up` (sem reset e com valor inicial na
        fonte, que um ASIC ignora), `no_init` (sem reset e sem valor
        inicial) e `items`, os sinais sem reset.
    """
    without = [bit for bit in bits if not bit.reset]
    uncovered: Counter[tuple[str, bool]] = Counter(
        (bit.signal, bit.init) for bit in without
    )
    initial = sum(bit.init for bit in without)
    return {
        "reset_covered": len(bits) - len(without),
        "power_up": initial,
        "no_init": len(without) - initial,
        "items": [
            {"signal": signal, "bits": count, "init": init}
            for (signal, init), count in sorted(uncovered.items())
        ],
    }


def _structure_findings(done: Synthesis, top: str) -> list[Finding]:
    """Acha latches, tri-states, memórias grandes e erros do Yosys."""
    if done.netlist is None or done.memories is None:
        return []
    found = [
        Finding("latch", f"latch {name}")
        for name in netlist.latches(done.netlist, top)
    ]
    found += [
        Finding("tristate", f"tri-state {name}")
        for name in netlist.tristates(done.netlist, top)
    ]
    found += [
        Finding(
            "inferred_memory",
            f"{m.name} is a memory of {m.words} x {m.width} made of logic",
        )
        for m in netlist.memories(done.memories, top)
        if m.words * m.width > MAX_INFERRED_BITS
    ]
    wrong = netlist.wrong_widths(done.netlist, top)
    found += [Finding("port_width", text) for text in (*done.resized, *wrong)]
    if done.problems:
        message = f"yosys check reported {done.problems} problems"
        found.append(Finding("netlist", message))
    return found


def _report(done: Synthesis, top: str) -> dict[str, Any]:
    """Reúne os números de uma netlist."""
    if done.netlist is None or done.memories is None:
        return {}
    bits = netlist.flop_bits(done.netlist, top)
    types = netlist.count_types(done.netlist, top)
    return {
        "cells": sum(types.values()),
        "cell_types": dict(sorted(types.items())),
        "flip_flop_bits": len(bits),
        "init_values": init_values(bits),
        "multipliers": netlist.multipliers(done.netlist, top),
        "inferred_memories": [
            m.as_json() for m in netlist.memories(done.memories, top)
        ],
    }


def _synthesis_error(log: str) -> str:
    """Devolve as linhas do log que dizem por que o Yosys parou."""
    lines = [
        line
        for line in log.splitlines()
        if "error" in line.lower() or line.startswith("ERROR")
    ]
    return " | ".join(lines[-5:]) or "yosys failed"


def _top_findings(design: AsicDesign) -> list[Finding]:
    """Recusa um top diferente do que a plataforma gera."""
    path = design.top_file
    if path.is_file() and path.read_text(encoding="utf-8") == render_asic_top(
        design.top
    ):
        return []
    message = f"{path.name} is missing or stale; run asic generate"
    return [Finding("stale_top", message)]


def _missing_findings(root: Path, sources: Iterable[str]) -> list[Finding]:
    """Recusa um projeto cujos arquivos não foram todos escritos."""
    return [
        Finding(
            "missing_source",
            f"{name} is missing; run generate-memory-map and asic generate",
        )
        for name in sources
        if not (root / name).is_file()
    ]


def check_design(design: AsicDesign, out: Path) -> CheckResult:
    """Sintetiza um projeto e confere sua netlist.

    Parameters
    ----------
    design : AsicDesign
        O projeto.
    out : Path
        Pasta da netlist e do log.

    Returns
    -------
    CheckResult
        Os achados e os números. A síntese não roda com um top
        desatualizado, um arquivo faltando ou uma fonte de fabricante.
    """
    macros = declared_macros(design, map_package(design))
    data: dict[str, Any] = {
        "top": design.top.entity,
        "macros": [macro.as_json() for macro in macros],
        "simulation": "not run by this command",
    }
    sources: tuple[str, ...] = ()
    blocking = _top_findings(design)
    if not blocking:
        sources = design_sources(design)
        blocking = _missing_findings(design.root, sources)
    if not blocking:
        blocking = vendor_findings(design.root, sources)
    if blocking:
        return CheckResult(tuple(blocking), data)
    top = design.top.entity
    done = synthesize(design.root, sources, top, out)
    if done.netlist is None:
        message = _synthesis_error(done.log)
        return CheckResult((Finding("synthesis", message),), data)
    found = netlist.black_boxes(done.netlist, top)
    findings = macro_findings(macros, found)
    findings += _structure_findings(done, top)
    data |= _report(done, top)
    data["black_boxes"] = [macro.as_json() for macro in grouped(found)]
    return CheckResult(tuple(findings), data)
