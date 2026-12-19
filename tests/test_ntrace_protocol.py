"""O ``decode`` da N-Trace e os traces do codificador de referência."""

import hashlib
from collections.abc import Iterator
from pathlib import Path

import pytest
from ntrace_support import (
    Listing,
    message,
    plain,
    register_jump,
    start,
    stream,
)
from support import check_equal

from riscv_tools.ntrace import Options, Tcode, protocol
from riscv_tools.ntrace.protocol import decode
from riscv_tools.trace_common.events import Retired
from riscv_tools.trace_common.instruction import Instruction, Kind
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.protocols import decoder
from riscv_tools.trace_common.settings import TraceSettings

FIXTURES = Path(__file__).parent / "fixtures" / "ntrace"
NTRACE = TraceSettings(enabled=True, protocol="NTRACE")
# SHA-256 dos PCs do exemplo, um por linha em hexadecimal.
EXPECTED = "540f8b184504420d8270e43aa193ed36d1b6802c057193ff3fb844eef73eba0a"
_KINDS = {"L": Kind.OTHER, "B": Kind.BRANCH, "J": Kind.JUMP}


def _trace(name: str) -> bytes:
    """Lê um trace guardado em hexadecimal."""
    return bytes.fromhex((FIXTURES / f"{name}.hex").read_text())


def _from_pcinfo(line: str) -> Instruction:
    """Monta a instrução de uma linha do código de referência."""
    address, kind, *target = line.split(",")
    at = int(address, 16)
    size = int(kind[-1])
    offset = int(target[0], 16) - at if target else 0
    if kind[0] == "R" or "I" in kind:
        rs1 = 1 if kind[0] == "R" else 10
        rd = 1 if kind[0] == "C" else 0
        return Instruction(at, 0x67, size, Kind.INDIRECT, 0, rd, rs1)
    if kind[0] == "C":
        return Instruction(at, 0x6F, size, Kind.JUMP, offset, 1)
    return Instruction(at, 0, size, _KINDS[kind[0]], offset)


@pytest.mark.parametrize(
    ("name", "return_mode"),
    [("btm", "NONE"), ("htm", "NONE"), ("csrpt", "FULL")],
)
def test_reference_encoder(name: str, return_mode: str) -> None:
    """O caminho decodificado é o que a referência codificou."""
    lines = (FIXTURES / "pcinfo.txt").read_text().splitlines()
    program = Listing(
        *[_from_pcinfo(line) for line in lines if line.startswith("0x")]
    )
    settings = NTRACE._replace(return_mode=return_mode)

    check_equal(len(program.addresses()), len(set(program.addresses())))
    found = decoder("NTRACE")(_trace(name), program, settings, {})

    text = "".join(
        f"{item.pc:x}\n" for item in found if isinstance(item, Retired)
    )
    check_equal(hashlib.sha256(text.encode()).hexdigest(), EXPECTED)


def test_reference_repeat_branch() -> None:
    """Um RepeatBranch depois de uma diferença não nula de endereço."""
    program = Listing(
        plain(0x100),
        register_jump(0x104),
        plain(0x200),
        register_jump(0x204),
    )

    found = decode(_trace("repeat"), program, NTRACE, {})

    check_equal(
        [item.pc for item in found if isinstance(item, Retired)],
        (
            [
                0x200,
                0x204,
                *[0x100, 0x104] * 4,
            ]
        ),
    )


def test_options() -> None:
    """As opções escolhem a fonte, a largura do SRC e o corte."""
    program = Program([(0x100, bytes.fromhex("13000000"))])
    # Um resto de mensagem antes, como numa RAM que deu a volta.
    tail = stream([message(Tcode.DIRECT_BRANCH, icnt=4000)])[1:]
    end = message(Tcode.PROG_TRACE_CORRELATION, evcode=0, cdf=0, icnt=2, src=3)
    data = tail + stream([start(0x100, src=3), end], 2)

    found = decode(
        data,
        program,
        NTRACE,
        {"src-bits": "2", "source": "3", "wrapped": "true"},
    )

    check_equal(list(found), [Retired(0x100)])


@pytest.mark.parametrize(
    ("options", "reason"),
    [
        ({"bpred": "1"}, "unknown N-Trace option bpred"),
        ({"all-jumps": "yes"}, "all-jumps must be"),
        ({"source": "-1"}, "source must not"),
        ({"src-bits": "13"}, "src-bits goes up to"),
    ],
)
def test_bad_options(options: dict[str, str], reason: str) -> None:
    """Uma opção desconhecida ou inválida é recusada."""
    with pytest.raises(ValueError, match=reason):
        decode(b"", Program([]), NTRACE, options)


@pytest.mark.parametrize(
    ("exponent", "depth"), [(0, 32), (3, 8), (5, 32), (6, 32)]
)
def test_the_return_stack_has_the_depth_of_the_platform(
    monkeypatch: pytest.MonkeyPatch, exponent: int, depth: int
) -> None:
    """A pilha do decodificador é a do codificador."""
    seen: list[Options] = []

    def fake(*found: object) -> Iterator[None]:
        seen.extend(item for item in found if isinstance(item, Options))
        return iter(())

    monkeypatch.setattr(protocol, "reconstruct", fake)
    settings = NTRACE._replace(return_mode="FULL", return_stack=exponent)
    protocol.decode(b"", Program([]), settings, {})
    check_equal(seen[0].stack_depth, depth)
