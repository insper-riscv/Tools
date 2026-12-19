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
from riscv_tools.trace_compare.model import (
    Divergence,
    MemAccess,
    Retired,
    is_compressed,
)

_Found = tuple[str, str]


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
        `derived` (from a masked value), `interrupt` and `trap`.
    hw_extra : int
        Instructions the design retired after the reference ended.
    """

    matched: int
    divergence: Divergence | None
    masked: dict[str, int] = field(default_factory=dict[str, int])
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
    bits = 0xFFFF if is_compressed(spike.insn) else 0xFFFF_FFFF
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
        if is_compressed(record.insn):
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

    def follow(self, record: Retired, reason: str) -> None:
        """Update the masked registers with a record.

        Parameters
        ----------
        record : Retired
            The reference record.
        reason : str
            Why its value isn't compared, "" when it is.
        """
        if reason:
            self.count(reason)
        if record.rd is None:
            return
        if reason:
            self.tainted.add(record.rd)
        else:
            self.tainted.discard(record.rd)


def _branch_note(record: Retired, derived: list[int]) -> str:
    """Explain a later pc divergence by a branch on a masked value.

    Parameters
    ----------
    record : Retired
        The reference record.
    derived : list of int
        The masked registers it reads.

    Returns
    -------
    str
        The note, "" when the record isn't such a branch.
    """
    if derived and is_branch(record.insn):
        return f"the previous branch read masked x{derived[0]}"
    return ""


def _diff(spike: Retired, hw: Retired, state: _State) -> _Found | None:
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
    state.pending_note = _branch_note(spike, derived)
    if spike.rd != hw.rd:
        return "rd", ""
    state.follow(spike, reason)
    if not reason and spike.rd is not None and spike.rd_value != hw.rd_value:
        return "rd_value", ""
    return _diff_mem(spike, hw, bool(derived))


def _diff_mem(spike: Retired, hw: Retired, derived: bool) -> _Found | None:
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
    found = _diff_access(a, b, derived)
    if found and any(
        _diff_access(other, b, derived) is None for other in a.also
    ):
        return None
    return found


def _diff_access(a: MemAccess, b: MemAccess, derived: bool) -> _Found | None:
    """Compare one access of the reference with one of the design."""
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
    last = spike[start - 1].pc
    return start > 0 and all(rec.pc == last for rec in spike[start:])


class _Design:
    """A cursor on the design trace that skips what is left out."""

    def __init__(self, hw: list[Retired], state: _State) -> None:
        """Place the cursor on the first record.

        Parameters
        ----------
        hw : list of Retired
            The trace of the design.
        state : _State
            Where the skipped traps are counted.
        """
        self.hw = hw
        self.state = state
        self.pos = 0
        self.skipped = 0
        self._in_handler = False

    def _skips(self, record: Retired) -> bool:
        """Tell whether a record is left out of the comparison.

        Parameters
        ----------
        record : Retired
            The record under the cursor.

        Returns
        -------
        bool
            True for an instruction that trapped and for the ones of
            an interrupt handler, when those are masked.
        """
        if record.event == "trap":
            self.state.count("trap")
            return True
        if not self.state.masks.interrupts:
            return False
        if record.event == "intr":
            self._in_handler = True
        if not self._in_handler:
            return False
        self._in_handler = record.insn != MRET
        self.skipped += 1
        return True

    def current(self) -> Retired | None:
        """Move past what is left out and give the next record.

        Returns
        -------
        Retired or None
            The record to compare, None at the end of the trace.
        """
        while self.pos < len(self.hw) and self._skips(self.hw[self.pos]):
            self.pos += 1
        return self.hw[self.pos] if self.pos < len(self.hw) else None

    def step(self) -> None:
        """Move the cursor past the record that was compared."""
        self.pos += 1


def _walk(
    spike: list[Retired], design: _Design, state: _State
) -> tuple[int, Divergence | None]:
    """Compare the records until one differs or the reference ends.

    Parameters
    ----------
    spike : list of Retired
        The reference trace.
    design : _Design
        The cursor on the trace of the design.
    state : _State
        The masked registers.

    Returns
    -------
    tuple
        The records compared and the first divergence, if any.
    """
    for index, ref in enumerate(spike):
        other = design.current()
        if other is None:
            if _spin_tail(spike, index):
                return index, None
            return index, Divergence(
                index, "length", ref, None, "design trace ended"
            )
        found = _diff(ref, other, state)
        if found is not None:
            return index, Divergence(index, found[0], ref, other, found[1])
        design.step()
    return len(spike), None


def compare_traces(
    spike: list[Retired],
    hw: list[Retired],
    masks: Masks | None = None,
    strict_length: bool = False,
) -> CompareResult:
    """Compare the two traces instruction by instruction.

    Parameters
    ----------
    spike : list of Retired
        The reference trace.
    hw : list of Retired
        The trace of the design.
    masks : Masks or None, optional
        What not to compare; nothing by default.
    strict_length : bool, optional
        Fail when the design retires more than the reference; by
        default they are counted, as the simulation may run on a few
        instructions after `tohost`.

    Returns
    -------
    CompareResult
        The first divergence, if any, and the counts.
    """
    state = _State(masks or Masks())
    design = _Design(hw, state)
    matched, div = _walk(spike, design, state)
    if div is not None:
        return _result(matched, div, design, 0)
    # O que se deixa de fora depois do fim não é registro a mais.
    first = design.current()
    extra = 0
    while design.current() is not None:
        extra += 1
        design.step()
    if strict_length and extra:
        div = Divergence(matched, "length", None, first, "extra records")
    return _result(matched, div, design, extra)


def _result(
    matched: int,
    divergence: Divergence | None,
    design: _Design,
    extra: int,
) -> CompareResult:
    """Build the result from the state of the comparison.

    Parameters
    ----------
    matched : int
        Records compared before the end.
    divergence : Divergence or None
        The difference found.
    design : _Design
        Holds the counts of what was left out.
    extra : int
        Records the design retired after the reference.

    Returns
    -------
    CompareResult
        The outcome.
    """
    counts = dict(design.state.counts)
    if design.skipped:
        counts["interrupt"] = design.skipped
    return CompareResult(matched, divergence, counts, extra)
