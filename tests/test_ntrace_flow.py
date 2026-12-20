"""A reconstrução do caminho a partir das mensagens da N-Trace."""

import pytest
from ntrace_support import (
    SPEC_CODE,
    Listing,
    branch,
    events,
    jump,
    message,
    pcs,
    plain,
    register_jump,
    start,
    stop,
    stream,
)
from support import check_equal

from riscv_tools import ntrace
from riscv_tools.ntrace import Options, Tcode
from riscv_tools.trace_common.events import Context, Lost, Retired, Trap
from riscv_tools.trace_common.instruction import Instruction, Kind, decode
from riscv_tools.trace_common.program import Program

# Um laço com chamada, retorno e salto por registrador carregado.
CALLS = Listing(
    jump(0x10, 0x40, rd=1),
    Instruction(0x14, 0, 4, offset=0x80, rd=5, upper="lui"),
    register_jump(0x18, rs1=5, offset=4),
    register_jump(0x40, rs1=1),
    plain(0x84),
    jump(0x88, 0x10),
)

TAKEN = [0x100, 0x102, 0x200]
SECOND = [0x100, 0x102, 0x106, 0x10A, 0x300]
NEITHER = [0x100, 0x102, 0x106, 0x10A, 0x10E, 0x110]


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        ([message(Tcode.DIRECT_BRANCH, icnt=3), stop(1)], TAKEN),
        ([message(Tcode.DIRECT_BRANCH, icnt=7), stop(2)], SECOND),
        ([stop(10)], NEITHER),
        ([stop(4, 0x3)], TAKEN),
        ([stop(9, 0x5)], SECOND),
        ([stop(10, 0x4)], NEITHER),
    ],
    ids=["btm-1", "btm-2", "btm-3", "htm-1", "htm-2", "htm-3"],
)
def test_spec_icnt_examples(
    messages: list[ntrace.Message], expected: list[int]
) -> None:
    """Os três fluxos do exemplo, em BTM e em HTM."""
    check_equal(pcs(SPEC_CODE, [start(0x100), *messages]), expected)


def test_spec_address_example() -> None:
    """Endereço completo seguido de duas diferenças por XOR."""
    code = Listing(
        register_jump(0x3FC04), register_jump(0x3F368), plain(0x3E100)
    )
    path = [
        start(0x3FC04),
        message(Tcode.INDIRECT_BRANCH, btype=0, icnt=2, uaddr=0x7B6),
        message(Tcode.INDIRECT_BRANCH, btype=0, icnt=2, uaddr=0x934),
        stop(2),
    ]

    check_equal(pcs(code, path), [0x3FC04, 0x3F368, 0x3E100])


@pytest.mark.parametrize(
    ("field", "bits", "xlen", "address"),
    [
        (0x7_FFFF_FFFF, 36, 64, 0xF_FFFF_FFFE),
        (0xF_1FFF_FFFF, 36, 64, 0xFFFF_FFFE_3FFF_FFFE),
        (0xF_FFFF_FFFF, 42, 64, 0x1F_FFFF_FFFE),
        (0x3F_FFFF, 24, 32, 0x007F_FFFE),
        (0xFF_FFFF, 24, 32, 0xFFFF_FFFE),
    ],
)
def test_extended_address(
    field: int, bits: int, xlen: int, address: int
) -> None:
    """O último bit transmitido se repete até a largura do endereço."""
    sync = ntrace.Message(
        Tcode.PROG_TRACE_SYNC,
        {"sync": 3, "icnt": 0, "faddr": field},
        address_bits=bits,
    )
    options = Options(xlen=xlen, extend_address=True)

    check_equal(
        pcs(Listing(plain(address)), [sync, stop(2)], options), [address]
    )


def test_implicit_return_and_sequential_jump() -> None:
    """Retorno e salto carregado não geram mensagem."""
    options = Options(implicit_return=True, sequential_jump=True)

    path = pcs(CALLS, [start(0x10), stop(12)], options)

    check_equal(path, [0x10, 0x40, 0x14, 0x18, 0x84, 0x88])


def test_auipc_target() -> None:
    """O auipc soma o PC dele ao valor carregado."""
    code = Listing(
        Instruction(0x100, 0, 4, offset=0x1000, rd=6, upper="auipc"),
        register_jump(0x104, rs1=6, offset=-8),
        plain(0x10F8),
    )

    path = pcs(code, [start(0x100), stop(6)], Options(sequential_jump=True))

    check_equal(path, [0x100, 0x104, 0x10F8])


def test_return_reported_when_the_optimization_is_off() -> None:
    """Sem a otimização, o retorno precisa da mensagem."""
    with pytest.raises(ntrace.TraceError, match="salto indireto"):
        pcs(CALLS, [start(0x10), stop(12)])


def test_mispredicted_return_takes_the_message_address() -> None:
    """A mensagem no retorno vale mais que a pilha."""
    back = message(
        Tcode.INDIRECT_BRANCH, btype=0, icnt=4, uaddr=(0x10 ^ 0x84) >> 1
    )

    path = pcs(
        CALLS, [start(0x10), back, stop(2)], Options(implicit_return=True)
    )

    check_equal(path, [0x10, 0x40, 0x84])


def test_coroutine_swap() -> None:
    """A troca de corrotina desempilha um endereço e empilha outro."""
    code = Listing(
        jump(0x0, 0x8, rd=1),
        register_jump(0x8, rs1=1, rd=5),
        register_jump(0x4, rs1=5),
        plain(0xC),
    )

    path = pcs(code, [start(0x0), stop(8)], Options(implicit_return=True))

    check_equal(path, [0x0, 0x8, 0x4, 0xC])


def test_absolute_jalr() -> None:
    """Um jalr com x0 de base leva ao próprio imediato."""
    code = Listing(Instruction(0x40, 0x67, 4, Kind.JUMP, 0x10), plain(0x10))

    check_equal(pcs(code, [start(0x40), stop(4)]), [0x40, 0x10])


def test_jump_table() -> None:
    """O destino de cm.jalt sai da tabela no ELF."""
    # cm.jalt 33 em 0x0 e a entrada 33 da tabela em 0x100.
    word = 0xA002 | (33 << 2)
    code = Program(
        [(0x0, word.to_bytes(2, "little")), (0x20, b"\x13\x00\x00\x00")]
    )
    code.segments.append((0x100 + 4 * 33, (0x21).to_bytes(4, "little")))

    with pytest.raises(ntrace.TraceError, match="salto indireto"):
        pcs(code, [start(0x0), stop(3)])
    code.set_jvt(0x100)
    check_equal(pcs(code, [start(0x0), stop(3)]), [0x0, 0x20])
    code.set_jvt(0x4000)
    with pytest.raises(ntrace.TraceError, match="jump table"):
        pcs(code, [start(0x0), stop(3)])


@pytest.mark.parametrize(
    "messages",
    [[message(Tcode.DIRECT_BRANCH, icnt=2), stop(2)], [stop(4, 0x3)]],
    ids=["btm", "htm"],
)
def test_all_jumps(messages: list[ntrace.Message]) -> None:
    """Com todos os saltos, o salto direto gasta mensagem ou bit."""
    code = Listing(jump(0x0, 0x8), plain(0x8))

    path = pcs(code, [start(0x0), *messages], Options(all_jumps=True))

    check_equal(path, [0x0, 0x8])


def test_icnt_full_and_history_full() -> None:
    """O ResourceFull soma no I-CNT e gasta histórico."""
    split = [
        start(0x100),
        message(Tcode.RESOURCE_FULL, rcode=0, rdata=5),
        stop(5),
    ]
    history = [
        start(0x100),
        message(Tcode.RESOURCE_FULL, rcode=1, rdata=0x3),
        stop(4, 0x1),
    ]

    check_equal(pcs(SPEC_CODE, split), NEITHER)
    check_equal(pcs(SPEC_CODE, history), TAKEN)


def test_repeated_history_and_repeated_branch() -> None:
    """HREPEAT e B-CNT refazem o mesmo trecho."""
    code = Listing(branch(0x0, 0x0), plain(0x4))
    repeated = [
        start(0x0),
        message(Tcode.RESOURCE_FULL, rcode=2, rdata=0x3, hrepeat=3),
        stop(10, 0x2),
    ]
    branches = [
        start(0x0),
        message(Tcode.DIRECT_BRANCH, icnt=2),
        message(Tcode.REPEAT_BRANCH, bcnt=2),
        stop(2),
    ]

    check_equal(pcs(code, repeated), [0x0, 0x0, 0x0, 0x0, 0x4])
    check_equal(pcs(code, branches), [0x0, 0x0, 0x0, 0x0])


def test_repeat_keeps_the_target() -> None:
    """A repetição não aplica o XOR do endereço outra vez."""
    code = Listing(register_jump(0x0), register_jump(0x40))
    path = [
        start(0x0),
        message(Tcode.INDIRECT_BRANCH, btype=0, icnt=2, uaddr=0x20),
        message(Tcode.REPEAT_BRANCH, bcnt=3),
        stop(2),
    ]

    check_equal(pcs(code, path), [0x0, 0x40, 0x40, 0x40, 0x40])


def test_sources_context_and_time() -> None:
    """SRC separa os harts e o tempo acumula sobre a sincronização."""
    sent = [
        start(0x100, src=1, tstamp=1000),
        start(0x300, src=2),
        # FORMAT 2, PRV 3, contexto 5.
        message(Tcode.OWNERSHIP, process=(5 << 5) | 0xE, src=1, tstamp=5),
    ]

    found = list(
        ntrace.reconstruct(
            ntrace.parse_stream(stream(sent, 2), 2),
            SPEC_CODE,
            Options(),
            source=1,
        )
    )

    check_equal(found, [Context(3, 5, 1005)])


@pytest.mark.parametrize(
    ("btype", "interrupt"), [(1, None), (2, False), (3, True)]
)
def test_trap(btype: int, interrupt: bool | None) -> None:
    """O trap informa o endereço interrompido e segue no tratador."""
    handler = message(
        Tcode.INDIRECT_BRANCH,
        btype=btype,
        icnt=1,
        uaddr=(0x100 ^ 0x300) >> 1,
    )

    found = events(SPEC_CODE, [start(0x100), handler, stop(2)])

    check_equal(
        found,
        (
            [
                Retired(0x100),
                Trap(None, interrupt, 0, 0x102),
                Retired(0x300),
            ]
        ),
    )


def test_lost_messages_resynchronize() -> None:
    """Depois do Error, nada vale até a próxima sincronização."""
    sent = [
        message(Tcode.DIRECT_BRANCH, icnt=9),
        start(0x100),
        message(Tcode.ERROR, etype=0, ecode=4),
        message(Tcode.DIRECT_BRANCH, icnt=9),
        message(Tcode.REPEAT_BRANCH, bcnt=1),
        message(Tcode.RESOURCE_FULL, rcode=0, rdata=9),
        message(Tcode.PROG_TRACE_SYNC, sync=7, icnt=0, faddr=0x300 >> 1),
        stop(2),
    ]

    check_equal(
        events(SPEC_CODE, sent),
        (
            [
                Lost("encoder overflow, ECODE 0x4"),
                Retired(0x300),
            ]
        ),
    )


@pytest.mark.parametrize(
    ("messages", "reason"),
    [
        ([message(Tcode.DIRECT_BRANCH, icnt=2)], "I-CNT não fecha"),
        ([message(Tcode.DIRECT_BRANCH, icnt=1)], "sem desvio"),
        ([stop(10, 0x2)], "sem bit"),
        ([stop(1, 0x3)], "sobraram"),
        ([stop(1, 0x0)], "bit de parada"),
        ([stop(200)], "no code at"),
        ([message(Tcode.REPEAT_BRANCH, bcnt=1)], "sem mensagem anterior"),
        (
            [message(Tcode.RESOURCE_FULL, rcode=1, rdata=0x3), stop(0)],
            "menor que",
        ),
    ],
)
def test_inconsistent_trace(
    messages: list[ntrace.Message], reason: str
) -> None:
    """Um trace que não combina com o programa é recusado."""
    with pytest.raises(ntrace.TraceError, match=reason):
        pcs(SPEC_CODE, [start(0x100), *messages])


def test_unknown_messages_change_nothing() -> None:
    """Código reservado e RCODE do fabricante não mudam o fluxo."""
    data = ntrace.build_message(start(0x100)) + bytes([56 << 2, 3])
    data += stream([message(Tcode.RESOURCE_FULL, rcode=8, rdata=1), stop(1)])

    found = ntrace.reconstruct(ntrace.parse_stream(data), SPEC_CODE, Options())

    check_equal(list(found), [Retired(0x100)])


def test_a_jalr_of_x0_lands_on_an_even_address() -> None:
    """O bit 0 do destino é zerado."""
    code = Listing(Instruction(0x100, 0x67, 4, Kind.JUMP, 0x201), plain(0x200))

    check_equal(pcs(code, [start(0x100), stop(4)]), [0x100, 0x200])


def test_an_extended_address_without_bits_is_zero() -> None:
    """Um campo vazio não tem bit de sinal para repetir."""
    sync = ntrace.Message(
        Tcode.PROG_TRACE_SYNC, {"sync": 3, "icnt": 0, "faddr": 0}
    )
    code = Listing(plain(0))
    options = Options(extend_address=True)
    found = ntrace.reconstruct([sync, stop(2)], code, options)

    check_equal(list(found), [Retired(0)])


@pytest.mark.parametrize(
    ("xlen", "address"), [(32, 0x8000_0004), (64, 0xFFFF_FFFF_8000_0004)]
)
def test_sequential_jump_wraps_to_the_address_width(
    xlen: int, address: int
) -> None:
    """Um `lui` com o bit 31 não dá um endereço negativo."""
    code = Listing(
        Instruction(0x100, 0, 4, offset=-0x8000_0000, rd=5, upper="lui"),
        register_jump(0x104, rs1=5, offset=4),
        plain(address),
    )
    options = Options(xlen=xlen, sequential_jump=True)

    path = pcs(code, [start(0x100), stop(6)], options)

    check_equal(path, [0x100, 0x104, address])


def test_popret_is_not_a_sequential_jump() -> None:
    """O `cm.popret` tira o `ra` da pilha, não do `lui` anterior."""
    code = Listing(
        Instruction(0x100, 0, 4, offset=0x200, rd=1, upper="lui"),
        decode(0x104, 0xBE42),
        plain(0x200),
    )

    with pytest.raises(ntrace.TraceError, match="salto indireto"):
        pcs(code, [start(0x100), stop(5)], Options(sequential_jump=True))
