"""Check that the netlist of an ASIC design can go to a library.

The check is structural: no vendor source, no latch, no tri-state, the
declared macros and only them as black boxes, every port with the width
its generics say and no large memory made of logic. It does not
simulate; the behaviour is checked by running programs on the top with
the models of the macros (`riscv-tools sim`).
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
    """Something the check found.

    Parameters
    ----------
    code : str
        `vendor_source`, `stale_top`, `missing_source`, `synthesis`,
        `latch`,
        `tristate`, `missing_macro`, `unexpected_black_box`,
        `port_width`, `inferred_memory` or `netlist`.
    message : str
        What was found.
    severity : str
        `error` or `warning`.
    """

    code: str
    message: str
    severity: str = "error"


@dataclass(frozen=True)
class CheckResult:
    """The report of a check.

    Parameters
    ----------
    findings : tuple of Finding
        What was found.
    data : dict of {str: Any}
        The numbers of the report.
    """

    findings: tuple[Finding, ...]
    data: dict[str, Any]

    @property
    def passed(self) -> bool:
        """True when no finding is an error."""
        return all(item.severity != "error" for item in self.findings)


def vendor_findings(root: Path, sources: Iterable[str]) -> list[Finding]:
    """Refuse a source that only an FPGA vendor can build.

    Parameters
    ----------
    root : Path
        The workspace root.
    sources : iterable of str
        The files of the design.

    Returns
    -------
    list of Finding
        One for each vendor source: in an `altera` folder, using a
        vendor library or instantiating a vendor megafunction.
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
    """Write a macro and its generics."""
    name, generics = item
    listed = ", ".join(f"{k}={v}" for k, v in generics)
    return f"{name}({listed})"


def macro_findings(
    declared: tuple[Macro, ...], found: list[Key]
) -> list[Finding]:
    """Compare the black boxes of the netlist with the declared ones.

    Parameters
    ----------
    declared : tuple of Macro
        What the platform asks for.
    found : list of Key
        The black boxes of the netlist.

    Returns
    -------
    list of Finding
        One for each macro that is missing and each black box that is
        not declared.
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
    """Split the stored bits by what gives them a value at start.

    Parameters
    ----------
    bits : list of FlopBit
        Every stored bit.

    Returns
    -------
    dict of {str: Any}
        `reset_covered`, `power_up` (no reset, with an initial value in
        the source, which an ASIC ignores), `no_init` (no reset and no
        initial value) and `items`, the signals without reset.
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
    """Find latches, tri-states, large memories and Yosys problems."""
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
    """Collect the numbers of a netlist."""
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
    """Give the lines of the log that tell why Yosys stopped."""
    lines = [
        line
        for line in log.splitlines()
        if "error" in line.lower() or line.startswith("ERROR")
    ]
    return " | ".join(lines[-5:]) or "yosys failed"


def _top_findings(design: AsicDesign) -> list[Finding]:
    """Refuse a top that is not the one the platform gives."""
    path = design.top_file
    if path.is_file() and path.read_text(encoding="utf-8") == render_asic_top(
        design.top
    ):
        return []
    message = f"{path.name} is missing or stale; run asic generate"
    return [Finding("stale_top", message)]


def _missing_findings(root: Path, sources: Iterable[str]) -> list[Finding]:
    """Refuse a design whose files were not all written."""
    return [
        Finding(
            "missing_source",
            f"{name} is missing; run generate-memory-map and asic generate",
        )
        for name in sources
        if not (root / name).is_file()
    ]


def check_design(design: AsicDesign, out: Path) -> CheckResult:
    """Synthesize a design and check its netlist.

    Parameters
    ----------
    design : AsicDesign
        The design.
    out : Path
        Folder of the netlist and the log.

    Returns
    -------
    CheckResult
        The findings and the numbers; synthesis does not run with a
        stale top, a missing file or a vendor source.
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
