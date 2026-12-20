"""Compara um trace de referência com o trace do design."""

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
    """O resultado de uma comparação.

    Attributes
    ----------
    matched : int
        Instruções que bateram antes da divergência (ou todas).
    divergence : Divergence or None
        A primeira diferença, None quando os traces concordam.
    masked : dict of {str: int}
        Quantos valores ficaram de fora, por motivo: `csr`, `mmio`,
        `derived` (de um valor mascarado), `interrupt` e `trap`.
    hw_extra : int
        Instruções que o design aposentou depois que a referência
        acabou.
    """

    matched: int
    divergence: Divergence | None
    masked: dict[str, int] = field(default_factory=dict[str, int])
    hw_extra: int = 0


def _same_insn(spike: Retired, hw: Retired) -> bool:
    """Compara as codificações pelo comprimento da de referência.

    Parameters
    ----------
    spike : Retired
        O registro de referência.
    hw : Retired
        O registro do design.

    Returns
    -------
    bool
        True quando são a mesma instrução.
    """
    bits = 0xFFFF if is_compressed(spike.insn) else 0xFFFF_FFFF
    return spike.insn == hw.insn & bits


class _State:
    """Os registradores cujo valor vem de um mascarado."""

    def __init__(self, masks: Masks) -> None:
        """Começa sem nenhum registrador mascarado.

        Parameters
        ----------
        masks : Masks
            O que a pessoa pediu para deixar de fora.
        """
        self.masks = masks
        self.tainted: set[int] = set()
        self.counts: dict[str, int] = {}
        self.pending_note = ""

    def count(self, reason: str) -> None:
        """Conta um valor deixado de fora.

        Parameters
        ----------
        reason : str
            A chave da contagem.
        """
        self.counts[reason] = self.counts.get(reason, 0) + 1

    def derived(self, record: Retired) -> list[int]:
        """Dá os registradores mascarados que uma instrução lê.

        Parameters
        ----------
        record : Retired
            A instrução.

        Returns
        -------
        list of int
            Os registradores; numa instrução comprimida, todos os
            mascarados, porque as fontes dela não são decodificadas.
        """
        if is_compressed(record.insn):
            return sorted(self.tainted)
        return [reg for reg in sources(record.insn) if reg in self.tainted]

    def reason(self, record: Retired, derived: list[int]) -> str:
        """Diz por que o valor de um registro não é comparado.

        Parameters
        ----------
        record : Retired
            O registro de referência.
        derived : list of int
            Os registradores mascarados que ele lê.

        Returns
        -------
        str
            `csr`, `mmio`, `derived` ou "" quando é comparado.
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
        """Atualiza os registradores mascarados com um registro.

        Parameters
        ----------
        record : Retired
            O registro de referência.
        reason : str
            Por que o valor dele não é comparado, "" quando é.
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
    """Explica uma divergência posterior de pc por um desvio mascarado.

    Parameters
    ----------
    record : Retired
        O registro de referência.
    derived : list of int
        Os registradores mascarados que ele lê.

    Returns
    -------
    str
        A nota, "" quando o registro não é um desvio desse tipo.
    """
    if derived and is_branch(record.insn):
        return f"the previous branch read masked x{derived[0]}"
    return ""


def _diff(spike: Retired, hw: Retired, state: _State) -> _Found | None:
    """Acha o primeiro campo em que dois registros diferem.

    Parameters
    ----------
    spike : Retired
        O registro de referência.
    hw : Retired
        O registro do design.
    state : _State
        Os registradores mascarados; é atualizado com este registro.

    Returns
    -------
    tuple of str or None
        O campo e uma nota, None quando os registros concordam.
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
    """Compara os acessos a dados de dois registros.

    Parameters
    ----------
    spike : Retired
        O registro de referência.
    hw : Retired
        O registro do design.
    derived : bool
        A instrução lê um registrador mascarado, então o endereço e o
        valor não são comparados.

    Returns
    -------
    tuple of str or None
        O campo e uma nota, None quando concordam.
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
    """Compara um acesso da referência com um do design."""
    if (a.write, a.size) != (b.write, b.size):
        return "mem", ""
    if derived:
        return None
    if a.address != b.address:
        return "mem", ""
    return ("mem_value", "") if a.value != b.value else None


def _spin_tail(spike: list[Retired], start: int) -> bool:
    """Diz se o resto da referência é o laço de espera.

    Parameters
    ----------
    spike : list of Retired
        O trace de referência.
    start : int
        O primeiro registro que o design não aposentou.

    Returns
    -------
    bool
        True quando todos repetem o pc do último comparado, que é o que
        o Spike faz até ler o `tohost`.
    """
    last = spike[start - 1].pc
    return start > 0 and all(rec.pc == last for rec in spike[start:])


class _Design:
    """Um cursor no trace do design que pula o que fica de fora."""

    def __init__(self, hw: list[Retired], state: _State) -> None:
        """Posiciona o cursor no primeiro registro.

        Parameters
        ----------
        hw : list of Retired
            O trace do design.
        state : _State
            Onde as traps puladas são contadas.
        """
        self.hw = hw
        self.state = state
        self.pos = 0
        self.skipped = 0
        self._in_handler = False

    def _skips(self, record: Retired) -> bool:
        """Diz se um registro fica de fora da comparação.

        Parameters
        ----------
        record : Retired
            O registro sob o cursor.

        Returns
        -------
        bool
            True para uma instrução que causou trap e para as de um
            tratador de interrupção, quando estas estão mascaradas.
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
        """Passa do que fica de fora e dá o próximo registro.

        Returns
        -------
        Retired or None
            O registro a comparar, None no fim do trace.
        """
        while self.pos < len(self.hw) and self._skips(self.hw[self.pos]):
            self.pos += 1
        return self.hw[self.pos] if self.pos < len(self.hw) else None

    def step(self) -> None:
        """Avança o cursor para além do registro comparado."""
        self.pos += 1


def _walk(
    spike: list[Retired], design: _Design, state: _State
) -> tuple[int, Divergence | None]:
    """Compara os registros até um diferir ou a referência acabar.

    Parameters
    ----------
    spike : list of Retired
        O trace de referência.
    design : _Design
        O cursor no trace do design.
    state : _State
        Os registradores mascarados.

    Returns
    -------
    tuple
        Os registros comparados e a primeira divergência, se houver.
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
    """Compara os dois traces instrução por instrução.

    Parameters
    ----------
    spike : list of Retired
        O trace de referência.
    hw : list of Retired
        O trace do design.
    masks : Masks or None, optional
        O que não comparar; por padrão, nada.
    strict_length : bool, optional
        Falha quando o design aposenta mais que a referência; por padrão
        essas instruções são contadas, porque a simulação pode seguir
        por algumas instruções depois do `tohost`.

    Returns
    -------
    CompareResult
        A primeira divergência, se houver, e as contagens.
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
    """Monta o resultado a partir do estado da comparação.

    Parameters
    ----------
    matched : int
        Registros comparados antes do fim.
    divergence : Divergence or None
        A diferença achada.
    design : _Design
        Guarda as contagens do que ficou de fora.
    extra : int
        Registros que o design aposentou depois da referência.

    Returns
    -------
    CompareResult
        O resultado.
    """
    counts = dict(design.state.counts)
    if design.skipped:
        counts["interrupt"] = design.skipped
    return CompareResult(matched, divergence, counts, extra)
