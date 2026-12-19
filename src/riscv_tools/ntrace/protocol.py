"""O decodificador da N-Trace no encaixe comum do ``trace decode``."""

from collections.abc import Iterator, Mapping

from riscv_tools.ntrace.flow import Options, reconstruct
from riscv_tools.ntrace.messages import parse_stream
from riscv_tools.trace_common.events import Event
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.settings import TraceSettings

# Opções do `trace decode --option`, todas desligadas por padrão. As de
# otimização repetem o que foi ligado no codificador.
_FLAGS = ("sequential-jump", "all-jumps", "extend-address", "wrapped")
_NUMBERS = ("src-bits", "source", "jvt")
# Largura máxima de trTeSrcBits.
_MAX_SRC_BITS = 12
# A N-Trace limita a pilha de retorno a 32 níveis.
_MAX_STACK = 32


def _flag(options: Mapping[str, str], name: str) -> bool:
    text = options.get(name, "false").lower()
    if text not in {"true", "false"}:
        raise ValueError(f"{name} must be true or false, not {text!r}")
    return text == "true"


def _number(options: Mapping[str, str], name: str) -> int | None:
    if name not in options:
        return None
    number = int(options[name], 0)
    if number < 0:
        raise ValueError(f"{name} must not be negative")
    return number


def _check_names(options: Mapping[str, str]) -> None:
    unknown = sorted(set(options) - set(_FLAGS) - set(_NUMBERS))
    if unknown:
        raise ValueError(f"unknown N-Trace option {unknown[0]}")


def _depth(exponent: int) -> int:
    # Sem o expoente vale o maior que o protocolo aceita.
    return min(1 << exponent, _MAX_STACK) if exponent else _MAX_STACK


def decode(
    data: bytes,
    program: Program,
    settings: TraceSettings,
    options: Mapping[str, str],
) -> Iterator[Event]:
    """Reconstrói a execução de um fluxo da N-Trace.

    Parameters
    ----------
    data : bytes
        O trace como foi gravado.
    program : Program
        O programa que rodou.
    settings : TraceSettings
        O trace da plataforma.
    options : Mapping[str, str]
        ``sequential-jump``, ``all-jumps``, ``extend-address`` e
        ``wrapped`` (true ou false); ``src-bits``, ``source`` e ``jvt``
        (números).

    Returns
    -------
    Iterator[Event]
        A execução, em ordem.

    Raises
    ------
    ValueError
        Se uma opção for inválida ou o trace não combinar com o ELF.
    """
    _check_names(options)
    src_bits = _number(options, "src-bits") or 0
    if src_bits > _MAX_SRC_BITS:
        raise ValueError(f"src-bits goes up to {_MAX_SRC_BITS}")
    modes = Options(
        xlen=program.xlen,
        implicit_return=settings.return_mode != "NONE",
        stack_depth=_depth(settings.return_stack),
        sequential_jump=_flag(options, "sequential-jump"),
        all_jumps=_flag(options, "all-jumps"),
        extend_address=_flag(options, "extend-address"),
    )
    jvt = _number(options, "jvt")
    if jvt is not None:
        program.set_jvt(jvt)
    messages = parse_stream(data, src_bits, _flag(options, "wrapped"))
    source = _number(options, "source") or 0
    return reconstruct(messages, program, modes, source)
