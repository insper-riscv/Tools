"""Fast estimate of the fit of a profile, without the Quartus.

The estimate adds the cost of each block of the profile with the
coefficients of the calibration table of the family (section 7.2 of the
plan). The mapping from the profile to the terms is one function,
``terms``, that the calibration also uses to fit the coefficients, so
the fit and the estimate cannot disagree about what a term means.
"""

import math
from dataclasses import dataclass, field

from riscv_tools.fit_estimate.lut_cost import lut_check
from riscv_tools.fit_estimate.policy import (
    Capacity,
    Finding,
    blocks_finding,
    logic_finding,
    uncalibrated_finding,
)
from riscv_tools.fit_estimate.table import CalibrationTable
from riscv_tools.memory_map.storage import LutMemory

BITS_PER_KBIT = 1024
CSR_EXTENSIONS = ("Zicsr", "Zicntr", "Zihpm")
FLAG_EXTENSIONS = ("Zicclsm", "Zifencei", "Zimop", "Zicond")
FLAG_EXTRAS = ("Zihintntl", "Zihintpause", "Interrupts")


@dataclass(frozen=True)
class IsaSpec:
    """The ISA of a profile.

    Parameters
    ----------
    base : str
        ``"rv32i"``, ``"rv32e"``, ``"rv64i"`` or ``"rv64e"``.
    extensions : frozenset of str
        Extensions of the profile, as the Core's matrix names them.
    extras : frozenset of str
        ``extras`` of the platform.
    """

    base: str = "rv32i"
    extensions: frozenset[str] = frozenset()
    extras: frozenset[str] = frozenset()


@dataclass(frozen=True)
class HpmSpec:
    """The size of the Zihpm of a profile.

    Parameters
    ----------
    counters : int
        Counters of the Zihpm (0 to 29).
    width : int
        Bits of each counter.
    """

    counters: int = 0
    width: int = 0


@dataclass(frozen=True)
class CacheSpec:
    """The caches of a profile.

    Parameters
    ----------
    icache_kbit : float or None
        Instruction cache in kbit, None without it.
    dcache_kbit : float or None
        Data cache in kbit, None without it.
    """

    icache_kbit: float | None = None
    dcache_kbit: float | None = None


@dataclass(frozen=True)
class MemorySpec:
    """The memories of a profile that take blocks of RAM or logic.

    Parameters
    ----------
    emulated_bytes : tuple of int
        Bytes of each emulated memory.
    register_blocks : int
        Blocks of RAM used by register files and buffers.
    word_bytes : tuple of int
        Bytes of each memory of 32-bit words in blocks that use only a
        power of two of the bits of a block.
    lut_memories : tuple of LutMemory
        Memories kept in logic.
    """

    emulated_bytes: tuple[int, ...] = ()
    register_blocks: int = 0
    word_bytes: tuple[int, ...] = ()
    lut_memories: tuple[LutMemory, ...] = ()


@dataclass(frozen=True)
class ProfileSpec:
    """What the estimate needs to know about a profile.

    Parameters
    ----------
    isa : IsaSpec
        The base, the extensions and the extras.
    hpm : HpmSpec
        The counters of the Zihpm.
    caches : CacheSpec
        The instruction and data caches.
    peripherals : frozenset of str
        Peripherals counted by the table (those it separates).
    backends : tuple of str
        Controllers of device (``sdram_16``, ``nor``, ...).
    memories : MemorySpec
        The emulated memories, the register blocks and the memories
        kept in logic.
    """

    isa: IsaSpec = IsaSpec()
    hpm: HpmSpec = HpmSpec()
    caches: CacheSpec = CacheSpec()
    peripherals: frozenset[str] = frozenset()
    backends: tuple[str, ...] = ()
    memories: MemorySpec = MemorySpec()


@dataclass(frozen=True)
class Estimate:
    """Result of the estimate of one profile on one board.

    Parameters
    ----------
    logic : float or None
        Logic estimated in the unit of the family, already multiplied by
        the ratio fit / synthesis; None without calibration.
    blocks : int
        Blocks of RAM the profile needs.
    findings : list of Finding
        V11, V12, V13 and V18.
    missing : tuple of str
        Terms of the profile whose coefficient is null.
    """

    logic: float | None
    blocks: int
    findings: list[Finding] = field(default_factory=list[Finding])
    missing: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        """Tell whether no finding is an error."""
        return all(finding.severity != "E" for finding in self.findings)


def _has(spec: ProfileSpec, name: str) -> bool:
    """Tell whether an extension is on, whichever list names it."""
    return name in spec.isa.extensions or name in spec.isa.extras


def _memory_blocks(spec: ProfileSpec, bits_per_block: int) -> int:
    """Count the blocks of the memories of a profile.

    A memory of 32-bit words uses 8 of each 10 bits of an M10K block (8
    of each 9 of an M9K), as the Quartus reports for ``block_ram``.
    """
    word_bits = 1 << (bits_per_block.bit_length() - 1)
    return sum(
        math.ceil(8 * size / bits_per_block)
        for size in spec.memories.emulated_bytes
    ) + sum(
        math.ceil(8 * size / word_bits) for size in spec.memories.word_bytes
    )


def terms(
    spec: ProfileSpec, bits_per_block: int | None = None
) -> dict[str, float]:
    """Map a profile to the value of each term of the model.

    The implications of the ISA are applied here: Zicntr and Zihpm imply
    Zicsr, M implies Zmmul, and Sscofpmf needs the Zihpm and the
    interrupts. A term absent from the result is zero.

    Parameters
    ----------
    spec : ProfileSpec
        The profile.
    bits_per_block : int, optional
        Bits of a block of RAM; with it the term of the glue of the
        emulated memories counts their blocks.

    Returns
    -------
    dict of {str: float}
        Coefficient path to the value it multiplies.
    """
    out: dict[str, float] = {f"core.{spec.isa.base}": 1.0}
    out.update(_isa_terms(spec))
    out.update(
        {f"extensions.{n}": 1.0 for n in FLAG_EXTENSIONS if _has(spec, n)}
    )
    out.update({f"extras.{n}": 1.0 for n in FLAG_EXTRAS if _has(spec, n)})
    out.update(_hpm_terms(spec))
    out.update(_cache_terms(spec))
    out.update({f"peripherals.{name}": 1.0 for name in spec.peripherals})
    out.update({f"backends.{name}": 1.0 for name in spec.backends})
    if bits_per_block and (
        spec.memories.emulated_bytes or spec.memories.word_bytes
    ):
        out["per_block_glue"] = float(_memory_blocks(spec, bits_per_block))
    return out


def _cache_terms(spec: ProfileSpec) -> dict[str, float]:
    """Return the two terms of each cache the profile has."""
    out: dict[str, float] = {}
    for cache, kbit in (
        ("icache", spec.caches.icache_kbit),
        ("dcache", spec.caches.dcache_kbit),
    ):
        if kbit is not None:
            out[f"cache.{cache}.c0"] = 1.0
            out[f"cache.{cache}.c1"] = float(kbit)
    return out


def _isa_terms(spec: ProfileSpec) -> dict[str, float]:
    """Return the terms of Zicsr, Zicntr, Zmmul and M."""
    out: dict[str, float] = {}
    isa_m = "M" in spec.isa.extensions
    if any(name in spec.isa.extensions for name in CSR_EXTENSIONS):
        out["extensions.Zicsr"] = 1.0
    if "Zicntr" in spec.isa.extensions:
        out["extensions.Zicntr"] = 1.0
    if isa_m or "Zmmul" in spec.isa.extensions:
        out["extensions.Zmmul"] = 1.0
    if isa_m:
        out["extensions.M"] = 1.0
    return out


def _hpm_terms(spec: ProfileSpec) -> dict[str, float]:
    """Return the terms of the Zihpm counters and of Sscofpmf."""
    if "Zihpm" not in spec.isa.extensions:
        return {}
    count = float(spec.hpm.counters)
    out = {
        "zihpm.a0": 1.0,
        "zihpm.a1": count,
        "zihpm.a2": count * spec.hpm.width,
    }
    if _has(spec, "Sscofpmf") and _has(spec, "Interrupts"):
        out["extras.Sscofpmf"] = 1.0
    return out


def blocks_needed(spec: ProfileSpec, bits_per_block: int) -> int:
    """Count the blocks of RAM of a profile (section 7.2 of the plan).

    Parameters
    ----------
    spec : ProfileSpec
        The profile.
    bits_per_block : int
        Bits of one block of the family.

    Returns
    -------
    int
        Blocks of the emulated memories, of the caches and of the
        registers.
    """
    memories = _memory_blocks(spec, bits_per_block)
    caches = sum(
        math.ceil(kbit * BITS_PER_KBIT / bits_per_block)
        for kbit in (spec.caches.icache_kbit, spec.caches.dcache_kbit)
        if kbit is not None
    )
    return memories + caches + spec.memories.register_blocks


def estimate_logic(
    spec: ProfileSpec, table: CalibrationTable, bits_per_block: int | None
) -> tuple[float, tuple[str, ...]]:
    """Add the known terms of the table.

    Parameters
    ----------
    spec : ProfileSpec
        The profile.
    table : CalibrationTable
        Calibration of the family.
    bits_per_block : int or None
        Bits of a block of RAM of the family.

    Returns
    -------
    tuple
        The sum of the terms with a coefficient and the paths of the
        terms that have none (null or absent from the table).
    """
    total = 0.0
    missing: list[str] = []
    values = terms(spec, bits_per_block)
    for path, value in values.items():
        if value == 0.0:
            continue
        coefficient = table.coefficients.get(path)
        if coefficient is None:
            missing.append(path)
        else:
            total += coefficient * value
    return total, tuple(missing)


def estimate(
    spec: ProfileSpec,
    table: CalibrationTable,
    capacity: Capacity,
    board: str,
) -> Estimate:
    """Estimate whether a profile fits a board (V11, V12, V13, V18).

    There is no option to force a result: the thresholds are constants
    of the policy. The logic is only an error when the family is
    validated (maximum error up to 10 %); until then the check gives
    V18 and the fit decides. Memories kept in logic that need more MLAB
    blocks or logic than the board has are always an error.

    Parameters
    ----------
    spec : ProfileSpec
        The profile with its backends.
    table : CalibrationTable
        Calibration of the family of the board.
    capacity : Capacity
        ``resources`` of the board.
    board : str
        Name of the board, for the messages.

    Returns
    -------
    Estimate
        The numbers and the findings.
    """
    blocks = blocks_needed(spec, capacity.bits_per_block)
    findings: list[Finding] = []
    block_issue = blocks_finding(blocks, capacity, board)
    if block_issue:
        findings.append(block_issue)
    total, missing = estimate_logic(spec, table, capacity.bits_per_block)
    known = any(v is not None for v in table.coefficients.values())
    core = total * (table.map_to_fit_ratio or 1.0) if known else 0.0
    # A lógica das memórias é medida no fit, então o que ela não deixa
    # caber é erro mesmo numa família sem tabela validada.
    in_logic, excess = lut_check(
        spec.memories.lut_memories, round(core), capacity, board
    )
    findings.extend(excess)
    if not known:
        findings.append(
            uncalibrated_finding(table.family, checked_memories=bool(excess))
        )
        return Estimate(None, blocks, findings, missing)
    logic = core + in_logic
    if missing:
        findings.append(uncalibrated_finding(table.family, ", ".join(missing)))
    if not table.logic_error_enabled:
        findings.append(
            uncalibrated_finding(
                table.family, "a validated error (maximum above 10 %)"
            )
        )
        return Estimate(logic, blocks, findings, missing)
    issue = logic_finding(
        round(logic), capacity, board, table.error.get("max_pct")
    )
    # O V12 das memórias em lógica já diz o que não cabe.
    if "V12" in [item.code for item in excess]:
        issue = None
    if issue and not (missing and issue.severity == "W"):
        findings.append(issue)
    return Estimate(logic, blocks, findings, missing)
