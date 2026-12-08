"""Compare a reference trace with the trace of the design."""

from dataclasses import dataclass, field

from riscv_tools.trace_compare.masks import (
    MRET,
    Masks,
    csr_read,
    in_ranges,
    is_branch,
    sources,
)
from riscv_tools.trace_compare.model import Divergence, Retired


@dataclass(frozen=True)
class CompareResult:
    """The outcome of a comparison.

    Attributes
    ----------
    matched : int
        Instructions that matched before the divergence (or all).
    divergence : Divergence or None
        The first difference, None when the traces agree.
    masked : dict of {str: int}
        How many values were left out, by reason: `csr`, `mmio`,
        `derived` (computed from a masked value), `interrupt` and `trap`.
    hw_extra : int
        Instructions the design retired after the reference ended.
    """

    matched: int
    divergence: Divergence | None
    masked: dict[str, int] = field(default_factory=dict)
    hw_extra: int = 0


def _same_insn(spike: Retired, hw: Retired) -> bool:
    """Compare the encodings by the length of the reference one.

    Parameters
    ----------
    spike : Retired
        The reference record.
    hw : Retired
        The record of the design.

    Returns
    -------
    bool
        True when they are the same instruction.
    """
    bits = 0xFFFF_FFFF if spike.insn & 3 == 3 else 0xFFFF
    return spike.insn == hw.insn & bits


class _State:
    """The registers whose value comes from a masked one."""

    def __init__(self, masks: Masks) -> None:
        """Start with no masked register.

        Parameters
        ----------
        masks : Masks
            What the person asked to leave out.
        """
        self.masks = masks
        self.tainted: set[int] = set()
        self.counts: dict[str, int] = {}
        self.pending_note = ""

    def count(self, reason: str) -> None:
        """Count one value left out.

        Parameters
        ----------
        reason : str
            The key of the count.
        """
        self.counts[reason] = self.counts.get(reason, 0) + 1

    def derived(self, record: Retired) -> list[int]:
        """Give the masked registers an instruction reads.

        Parameters
        ----------
        record : Retired
            The instruction.

        Returns
        -------
        list of int
            The registers; for a compressed instruction, all of the
            masked ones, as its sources aren't decoded.
        """
        if record.insn & 3 != 3:
            return sorted(self.tainted)
        return [reg for reg in sources(record.insn) if reg in self.tainted]

    def reason(self, record: Retired, derived: list[int]) -> str:
        """Tell why the value of a record isn't compared, if it isn't.

        Parameters
        ----------
        record : Retired
            The reference record.
        derived : list of int
            The masked registers it reads.

        Returns
        -------
        str
            `csr`, `mmio`, `derived` or "" when it is compared.
        """
        csr = csr_read(record)
        if csr is not None and csr in self.masks.csrs:
            return "csr"
        mem = record.mem
        if (
            mem is not None
            and not mem.write
            and in_ranges(mem.address, self.masks.mmio)
        ):
            return "mmio"
        return "derived" if derived else ""


def _diff(spike: Retired, hw: Retired, state: _State) -> tuple[str, str] | None:
    """Find the first field where two records differ.

    Parameters
    ----------
    spike : Retired
        The reference record.
    hw : Retired
        The record of the design.
    state : _State
        The masked registers; it is updated with this record.

    Returns
    -------
    tuple of str or None
        The field and a note, None when the records agree.
    """
    if spike.pc != hw.pc:
        return "pc", state.pending_note
    if not _same_insn(spike, hw):
        return "insn", ""
    derived = state.derived(spike)
    reason = state.reason(spike, derived)
    state.pending_note = (
        f"the previous branch read masked x{derived[0]}"
        if derived and is_branch(spike.insn)
        else ""
    )
    if spike.rd != hw.rd:
        return "rd", ""
    if reason:
        state.count(reason)
        if spike.rd is not None:
            state.tainted.add(spike.rd)
    elif spike.rd is not None:
        state.tainted.discard(spike.rd)
        if spike.rd_value != hw.rd_value:
            return "rd_value", ""
    return _diff_mem(spike, hw, bool(derived))


def _diff_mem(spike: Retired, hw: Retired, derived: bool) -> tuple[str, str] | None:
    """Compare the data accesses of two records.

    Parameters
    ----------
    spike : Retired
        The reference record.
    hw : Retired
        The record of the design.
    derived : bool
        The instruction reads a masked register, so its address and
        value aren't compared.

    Returns
    -------
    tuple of str or None
        The field and a note, None when they agree.
    """
    a, b = spike.mem, hw.mem
    if a is None or b is None:
        return None if a is b else ("mem", "")
    if (a.write, a.size) != (b.write, b.size):
        return "mem", ""
    if derived:
        return None
    if a.address != b.address:
        return "mem", ""
    return ("mem_value", "") if a.value != b.value else None


def _spin_tail(spike: list[Retired], start: int) -> bool:
    """Tell whether the rest of the reference is the wait loop.

    Parameters
    ----------
    spike : list of Retired
        The reference trace.
    start : int
        The first record the design didn't retire.

    Returns
    -------
    bool
        True when they all repeat the pc of the last compared one,
        which is what Spike does until it reads `tohost`.
    """
    return start > 0 and all(rec.pc == spike[start - 1].pc for rec in spike[start:])


def compare_traces(
    spike: list[Retired],
    hw: list[Retired],
    masks: Masks = Masks(),
    strict_length: bool = False,
) -> CompareResult:
    """Compare the two traces instruction by instruction.

    Parameters
    ----------
    spike : list of Retired
        The reference trace.
    hw : list of Retired
        The trace of the design.
    masks : Masks, optional
        What not to compare.
    strict_length : bool, optional
        Fail when the design retires more than the reference; by
        default they are counted, as the simulation may run on a few
        instructions after `tohost`.

    Returns
    -------
    CompareResult
        The first divergence, if any, and the counts.
    """
    state = _State(masks)
    pos = skipped = 0
    skipping = False
    for index, ref in enumerate(spike):
        while pos < len(hw):
            if hw[pos].event == "trap":
                state.count("trap")
                pos += 1
                continue
            if not masks.interrupts:
                break
            if hw[pos].event == "intr":
                skipping = True
            if not skipping:
                break
            skipping = hw[pos].insn != MRET
            pos += 1
            skipped += 1
        if pos >= len(hw):
            if _spin_tail(spike, index):
                break
            div = Divergence(index, "length", ref, None, "design trace ended")
            return _result(index, div, state, skipped, 0)
        found = _diff(ref, hw[pos], state)
        if found is not None:
            div = Divergence(index, found[0], ref, hw[pos], found[1])
            return _result(index, div, state, skipped, 0)
        pos += 1
    extra = len(hw) - pos
    if strict_length and extra:
        div = Divergence(len(spike), "length", None, hw[pos], "extra records")
        return _result(len(spike), div, state, skipped, extra)
    return _result(len(spike), None, state, skipped, extra)


def _result(
    matched: int,
    divergence: Divergence | None,
    state: _State,
    skipped: int,
    extra: int,
) -> CompareResult:
    """Build the result from the state of the comparison.

    Parameters
    ----------
    matched : int
        Records compared before the end.
    divergence : Divergence or None
        The difference found.
    state : _State
        Holds the counts of masked values.
    skipped : int
        Records of interrupt handlers left out.
    extra : int
        Records the design retired after the reference.

    Returns
    -------
    CompareResult
        The outcome.
    """
    counts = dict(state.counts)
    if skipped:
        counts["interrupt"] = skipped
    return CompareResult(matched, divergence, counts, extra)
