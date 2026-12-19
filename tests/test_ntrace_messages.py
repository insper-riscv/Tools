"""O transporte e os campos das mensagens da N-Trace."""

import pytest
from ntrace_support import message
from support import check, check_equal, check_false

from riscv_tools import ntrace
from riscv_tools.ntrace import Tcode


def test_spec_byte_example() -> None:
    """Os bytes da tabela de MDO e MSEO da especificação."""
    data = bytes([0xFF, 0x70, 0xD0, 0x1D, 0x1D, 0xF8, 0xFF, 0xFF])

    (found,) = list(ntrace.parse_stream(data))

    check_equal(found.tcode, Tcode.INDIRECT_BRANCH_HIST)
    check_equal(
        found.fields, {"btype": 0, "icnt": 0x7D, "uaddr": 7, "hist": 0xFFE}
    )
    check(found.tstamp is None)
    check_equal(ntrace.build_message(found), data[1:-1])


ROUND_TRIPS = [
    message(Tcode.OWNERSHIP, process=0x3B2),
    message(Tcode.DIRECT_BRANCH, icnt=0),
    message(Tcode.INDIRECT_BRANCH, btype=3, icnt=5, uaddr=0x934),
    message(Tcode.ERROR, etype=0, ecode=4),
    message(Tcode.PROG_TRACE_SYNC, sync=1, icnt=0, faddr=0),
    message(Tcode.DIRECT_BRANCH_SYNC, sync=2, icnt=300, faddr=0x1FE02),
    message(
        Tcode.INDIRECT_BRANCH_SYNC, sync=7, btype=1, icnt=1, faddr=0x40000000
    ),
    message(Tcode.RESOURCE_FULL, rcode=0, rdata=9),
    message(Tcode.RESOURCE_FULL, rcode=2, rdata=0x55555555, hrepeat=10),
    message(
        Tcode.INDIRECT_BRANCH_HIST_SYNC,
        sync=6,
        btype=0,
        icnt=4,
        faddr=2,
        hist=0x3,
    ),
    message(Tcode.REPEAT_BRANCH, bcnt=65),
    message(Tcode.PROG_TRACE_CORRELATION, evcode=4, cdf=1, icnt=2, hist=1),
]


@pytest.mark.parametrize("sent", ROUND_TRIPS, ids=lambda item: item.name)
@pytest.mark.parametrize("src_bits", [0, 2, 12])
@pytest.mark.parametrize("tstamp", [None, 0, 1 << 40])
def test_round_trip(
    sent: ntrace.Message, src_bits: int, tstamp: int | None
) -> None:
    """Toda mensagem volta igual, com ou sem SRC e carimbo de tempo."""
    source = (1 << src_bits) - 1 if src_bits else 0
    wanted = ntrace.Message(sent.tcode, sent.fields, source, tstamp)

    data = ntrace.build_message(wanted, src_bits)

    (found,) = list(ntrace.parse_stream(data, src_bits))

    check_equal(
        (found.tcode, dict(found.fields)), (wanted.tcode, wanted.fields)
    )
    check_equal((found.src, found.tstamp), (source, tstamp))


def test_truncated_ends_are_dropped() -> None:
    """A memória circular começa no meio de uma mensagem."""
    whole = ntrace.build_message(message(Tcode.DIRECT_BRANCH, icnt=200))
    data = whole[1:] + whole + whole[:-1]

    found = ntrace.parse_stream(data, wrapped=True)

    check_equal([item.fields["icnt"] for item in found], [200])


def test_reserved_mseo() -> None:
    """O código de MSEO reservado encerra a leitura."""
    with pytest.raises(ntrace.TraceError, match="reservado"):
        list(ntrace.parse_stream(bytes([0x0E])))


def test_short_message() -> None:
    """Uma mensagem sem um campo obrigatório é recusada."""
    data = bytes([Tcode.INDIRECT_BRANCH << 2, 3])

    with pytest.raises(ntrace.TraceError, match="curta"):
        list(ntrace.parse_stream(data))


def test_cut_fixed_field() -> None:
    """Um campo fixo que não cabe é recusado."""
    data = bytes([Tcode.DIRECT_BRANCH << 2, 3])

    with pytest.raises(ntrace.TraceError, match="cortado"):
        list(ntrace.parse_stream(data, src_bits=12))


def test_vendor_message() -> None:
    """Um código do fabricante passa sem campos."""
    (found,) = list(ntrace.parse_stream(bytes([56 << 2, 3])))

    check_equal(found.name, "TCODE_56")
    check_false(found.fields)
