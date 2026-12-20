"""Testes do decodificador da E-Trace.

Os vetores vêm dos testes do `riscv-etrace`, um decodificador
independente (ver `fixtures/etrace/NOTICE`).
"""

from pathlib import Path
from typing import Any

import pytest
import yaml
from etrace_support import Bits, as_report, as_support, run_case, vectors
from support import check, check_equal, check_false
from trace_support import BASE, add_symbol, words, write_elf

from riscv_tools.etrace.data import DataDecoder, DataLayout
from riscv_tools.etrace.decoder import Decoder
from riscv_tools.etrace.encapsulation import Framing, align, packets
from riscv_tools.etrace.history import Predictor, ReturnStack, TargetCache
from riscv_tools.etrace.parameters import (
    EncoderParameters,
    from_settings,
    override,
)
from riscv_tools.etrace.payload import (
    DataModes,
    Report,
    Support,
    Synchronization,
    parse,
)
from riscv_tools.etrace.protocol import decode
from riscv_tools.etrace.walker import Walker
from riscv_tools.trace_common import events as ev
from riscv_tools.trace_common.instruction import Kind
from riscv_tools.trace_common.program import Program, load_program
from riscv_tools.trace_common.settings import load_settings, settings_from

_DATA = vectors()
# Cabeçalho de um tipo de pacote no envelope, com `type-bits` 1.
_DATA_TYPE = 1


def _used_irdepth(case: dict[str, Any]) -> bool:
    """Diz se o vetor depende do `irdepth` da versão 2.0."""
    reported = any(s["packet"].get("irreport") for s in case["steps"])
    return reported and case["options"].get("iret_version") != "Extension"


@pytest.mark.parametrize(
    "case",
    [c for c in _DATA["cases"] if not _used_irdepth(c)],
    ids=lambda c: c["name"],
)
def test_riscv_etrace_vector(case: dict[str, Any]) -> None:
    """Reconstrói o mesmo caminho do vetor."""
    run_case(case, _DATA["programs"][case["program"]])


def test_irdepth_of_version_two_is_refused() -> None:
    """Recusa o `irdepth` da versão 2.0."""
    old = next(c for c in _DATA["cases"] if _used_irdepth(c))
    payload = Bits().add(2, 2).add(0, 31).add(0, 1).add(0, 1).add(1, 1)
    value = int.from_bytes(payload.payload(), "little")
    with pytest.raises(ValueError, match="irdepth"):
        parse(
            value,
            payload.width,
            EncoderParameters(implicit_return=True, iret_extension=False),
        )
    check(old["options"]["implicit_return"])


def test_compressed_packet_is_sign_extended() -> None:
    """Estende o sinal de uma carga curta."""
    # Formato 2 com todos os bits altos iguais: um byte só.
    found = as_report(parse(0b11111110, 8, EncoderParameters()))
    check_equal(found.address, 2**31 - 1)
    check_false(found.notify)
    check_false(found.updiscon)
    check_false(found.irreport)


def test_standard_support_packet() -> None:
    """Lê o pacote de apoio padrão."""
    bits = Bits().add(3, 2).add(3, 2).add(1, 1).add(0, 2).add(1, 2)
    for flag in (1, 1, 1, 1, 0, 1, 0, 1):
        bits.add(flag, 1)
    bits.add(2, 3).add(1, 2).add(3, 3).add(0, 4).add(4, 3).add(5, 3)
    bits.add(1, 1).add(1, 1)
    # `mmacas_ext`, `noaddr`, `nodata`, `full_daddress` e `full_data`.
    bits.add(1, 1).add(0, 1).add(1, 1).add(0, 1).add(0, 1)
    found = as_support(parse(bits.value, bits.width, EncoderParameters()))
    check_equal(found.data, DataModes(True, False, True, False, False))
    check_equal(
        (found.enabled, found.status, found.data_lost), (True, 1, True)
    )
    modes = found.parameters
    check(modes.sequential_jump)
    check(modes.implicit_return)
    check(modes.branch_prediction)
    check(modes.jump_target_cache)
    check(modes.full_address)
    check_false(modes.implicit_exception)
    check_equal((modes.time_width, modes.f0s_width), (32, 1))
    check_equal((modes.return_stack_size, modes.bpred_size), (3, 4))
    check_equal(modes.cache_size, 5)


def test_extension_packets() -> None:
    """Lê contagem de preditor e índice de cache."""
    both = EncoderParameters(
        f0s_width=1,
        cache_size=3,
        branch_prediction=True,
        jump_target_cache=True,
    )
    count = Bits().add(0, 2).add(0, 1).add(7, 32).add(2, 2)
    count.add(5, 31).add(0, 1).add(0, 1).add(0, 1).add(0, 8)
    found = as_report(parse(count.value, count.width, both))
    check_equal(
        (found.predicted_count, found.branch_format, found.address), (7, 2, 5)
    )
    index = Bits().add(0, 2).add(1, 1).add(6, 3).add(0, 5).add(0, 1)
    index.add(0, 8)
    found = as_report(parse(index.value, index.width, both))
    check_equal((found.cache_index, found.branches), (6, None))


def test_predictor_changes_after_two_misses() -> None:
    """Só troca de um estado forte após dois erros."""
    predictor = Predictor(EncoderParameters(bpred_size=2))
    # O estado inicial é fraco: um resultado já troca a previsão.
    check_false(predictor.predict(BASE))
    predictor.update(BASE, True)
    check(predictor.predict(BASE))
    predictor.update(BASE, False)
    check(predictor.predict(BASE))
    predictor.update(BASE, False)
    check_false(predictor.predict(BASE))
    predictor.clear()
    check_false(predictor.predict(BASE))


def test_return_stack_and_cache() -> None:
    """Descarta a entrada mais antiga e indexa."""
    stack = ReturnStack(
        EncoderParameters(implicit_return=True, return_stack_size=1)
    )
    for link in (4, 8, 8, 12):
        stack.push(link)
    check_equal([stack.pop(), stack.pop()], [12, 8])
    cache = TargetCache(
        EncoderParameters(cache_size=2, jump_target_cache=True)
    )
    cache.update(BASE + 2)
    check_equal(cache.lookup(1), BASE + 2)
    with pytest.raises(ValueError, match="empty"):
        cache.lookup(0)


def test_parameters_from_the_platform_and_the_command_line() -> None:
    """Junta plataforma e opções."""
    settings = settings_from(
        {
            "DBG_TRACE_RETURN_MODE": "COUNTER",
            "DBG_TRACE_RETURN_STACK": 3,
            "DBG_TRACE_BPRED_BITS": 2,
            "DBG_TRACE_JTC_BITS": 2,
        }
    )
    found = from_settings(settings, 32)
    check_equal((found.call_counter_size, found.return_stack_size), (3, 0))
    check_equal(found.f0s_width, 1)
    check_equal(override(found, "trap-vector", "0x101").trap_vector, 0x101)
    check(override(found, "full-address", "true").full_address)
    with pytest.raises(ValueError, match="unknown"):
        override(found, "nothing", "1")
    with pytest.raises(ValueError, match="true or false"):
        override(found, "full-address", "1")


def test_a_mispredicted_last_branch_takes_the_other_way() -> None:
    """O desvio em que o preditor errou sai ao contrário da previsão."""
    # 33 vezes `c.beqz a0, +4` e dois `c.ebreak`.
    code = words(*[0xC111] * 33, 0x9002, 0x9002)
    found = from_settings(settings_from({"DBG_TRACE_BPRED_BITS": 6}), 32)
    decoder = Decoder(Program([(BASE, code)]), found)
    decoder.feed(Synchronization(0, branch=1, address=BASE >> 1))
    # 31 acertos e o erro no último, sem endereço (`branch_fmt` 0).
    events = decoder.feed(Report(predicted_count=0, branch_format=0))
    events += decoder.feed(Report(address=68 >> 1))
    pcs = [e.pc - BASE for e in events if isinstance(e, ev.Retired)]
    check_equal(pcs[-2:], [64, 68])


def test_jalr_targets_drop_the_low_bit() -> None:
    """Um `jalr` de base `x0` e imediato ímpar cai num endereço par."""
    target = (0x100, words(0x9002))
    program = Program([(BASE, words(0x10100067)), target])
    walker = Walker(program, EncoderParameters())
    walker.cursor.pc = BASE
    walker.step(None)
    check_equal(walker.cursor.pc, 0x100)


def test_options_win_over_the_support_packet() -> None:
    """A linha de comando vale mais que o pacote gravado no trace."""
    program = Program([(BASE, words(0x9002))])

    def adjust(found: EncoderParameters) -> EncoderParameters:
        return override(found, "full-address", "true")

    decoder = Decoder(program, EncoderParameters(), adjust)
    recorded = EncoderParameters(full_address=False)
    events = decoder.feed(Support(True, 0, recorded, data_lost=True))
    check(decoder.parameters.full_address)
    check_equal(events, [ev.Lost("the encoder dropped data packets")])


def test_the_envelope_time_is_reported() -> None:
    """O carimbo do envelope sai com o contexto atual."""
    data, program = _trace()
    start, end = data[1 : 1 + data[0]], data[2 + data[0] :]
    stamped = bytes([0x80 | len(start), 5]) + start
    stamped += bytes([0x80 | len(end), 9]) + end
    options = {"time-bytes": "1"}
    found = list(decode(stamped, program, settings_from({}), options))
    contexts = [e.time for e in found if isinstance(e, ev.Context)]
    check_equal(contexts, [5, 9])


@pytest.mark.parametrize(
    ("layout", "bits", "message"),
    [
        (DataLayout(legacy=True), Bits().add(5, 3).add(3, 2), "CSR subformat"),
        (DataLayout(), Bits().add(2, 2).add(1, 4), "reserved subformat"),
    ],
)
def test_data_refuses_what_it_cannot_read(
    layout: DataLayout, bits: Bits, message: str
) -> None:
    """Formato reservado ou sem suporte é erro, não um acesso errado."""
    with pytest.raises(ValueError, match=message):
        _access(layout, bits)


def test_data_operand_is_sign_extended() -> None:
    """Um operando negativo comprimido volta à largura do acesso."""
    bits = Bits().add(2, 2).add(0b1001, 4).add(2, 2).add(0, 2).add(0, 2)
    bits.add(0xFF, 8).add(0, 2).add(9, 8).add(0x400, 32)
    found = _access(DataLayout(), bits)
    check_equal(found, ev.DataAccess("atomic", 0x1000, 9, 4, _MINUS_ONE))


def test_framing_splits_source_time_and_type() -> None:
    """Separa os campos do envelope."""
    framing = Framing(source_bits=8, time_bytes=2, type_bits=1)
    body = bytes([0x07]) + bytes([0x34, 0x12]) + bytes([0b101])
    stream = b"\x00\x80" + bytes([0x81]) + body + bytes([0x05, 0x01])
    found = next(iter(packets(stream, framing)))
    check_equal((found.source, found.time, found.kind), (7, 0x1234, 1))
    check_equal((found.value, found.bits), (0b10, 7))


def test_align_waits_for_a_synchronization_sequence() -> None:
    """Acha o primeiro pacote íntegro."""
    stream = b"\x07\x00\x00\x01" + bytes(31) + b"\x80\x02ab"
    check_equal(align(stream, Framing()), 36)
    check_equal(align(b"\x01\x02", Framing()), 2)


def _trace() -> tuple[bytes, Program]:
    """Um laço de três voltas seguido de um `ebreak`."""
    # c.li a0,3; c.addi a0,-1; c.bnez a0,-2; c.ebreak
    program = Program([(BASE, words(0x450D, 0x157D, 0xFD7D, 0x9002))])
    start = Bits().add(3, 2).add(0, 2).add(1, 1).add(3, 2).add(BASE >> 1, 31)
    # Dois desvios tomados e um não, no endereço do `ebreak`.
    end = Bits().add(1, 2).add(3, 5).add(0b100, 3).add(3, 31)
    end.add(0, 1).add(0, 1).add(0, 1).add(0, 8)
    return start.packet() + end.packet(), program


def test_decode_rebuilds_the_loop() -> None:
    """Repete um laço pelo mapa de desvios."""
    data, program = _trace()
    found = list(decode(data, program, settings_from({}), {}))
    pcs = [e.pc - BASE for e in found if isinstance(e, ev.Retired)]
    check_equal(pcs, [0, 2, 4, 2, 4, 2, 4, 6])
    check_equal(found[0], ev.Context(3, 0, None))


def test_decode_skips_until_a_synchronization() -> None:
    """Pula o que vem antes de sincronizar."""
    data, program = _trace()
    lost = bytes([0x01, 0x02]) + bytes(31) + data
    options = {"wrapped": "true"}
    found = list(decode(lost, program, settings_from({}), options))
    check_equal(sum(isinstance(e, ev.Retired) for e in found), 8)
    found = list(decode(b"\x01\x02" + data, program, settings_from({}), {}))
    check_equal(
        found[0], ev.Lost("1 packets before the first synchronization")
    )


def test_decode_names_the_packet_that_does_not_match() -> None:
    """O erro cita o pacote."""
    data, program = _trace()
    with pytest.raises(ValueError, match="packet 1"):
        list(decode(data, Program([(BASE, words(0x9002))]), _NONE, {}))
    check_equal(program.xlen, 32)


_NONE = settings_from({})
# -1 na largura de um acesso de 4 bytes.
_MINUS_ONE = 2**32 - 1


def _access(layout: DataLayout, bits: Bits) -> ev.DataAccess | None:
    """Decodifica um pacote de dados isolado."""
    value = int.from_bytes(bits.payload(), "little")
    return DataDecoder(layout).feed(value, 8 * len(bits.payload()))


def test_data_store_then_differential_load() -> None:
    """Desfaz a diferença de endereço e valor."""
    decoder = DataDecoder(DataLayout())
    store = Bits().add(0, 2).add(2, 2).add(2, 2).add(0, 2).add(1, 2)
    store.add(0x1234, 16).add(0x400, 32)
    found = decoder.feed(int.from_bytes(store.payload(), "little"), 64)
    check_equal(found, ev.DataAccess("store", 0x1000, 0x1234, 4))
    load = Bits().add(0, 2).add(0, 2).add(2, 2).add(1, 2).add(0, 2)
    load.add(0x01, 8).add(1, 32)
    value = int.from_bytes(load.payload(), "little")
    found = decoder.feed(value, 8 * len(load.payload()))
    check_equal(found, ev.DataAccess("load", 0x1004, 0x1235, 4))


def test_data_multiple_access_reads_like_a_single_one() -> None:
    """Cada acesso de um `cm.push` vem num pacote de `format` 1."""
    decoder = DataDecoder(DataLayout())
    first = Bits().add(1, 2).add(2, 2).add(2, 2).add(0, 2).add(1, 2)
    first.add(0x1234, 16).add(0x400, 32)
    second = Bits().add(1, 2).add(2, 2).add(2, 2).add(1, 2).add(0, 2)
    second.add(0x05, 8).add(0xFFFFFFFF, 32)
    found = [
        decoder.feed(
            int.from_bytes(bits.payload(), "little"),
            8 * len(bits.payload()),
        )
        for bits in (first, second)
    ]
    check_equal(
        found,
        [
            ev.DataAccess("store", 0x1000, 0x1234, 4),
            ev.DataAccess("store", 0x0FFC, 0x05 ^ 0x1234, 4),
        ],
    )


def test_data_address_only_and_data_only() -> None:
    """Lê os dois modos parciais."""
    bits = Bits().add(0, 2).add(1, 2).add(1, 2).add(0, 1).add(0x1003, 32)
    found = _access(DataLayout(no_data=True), bits)
    check_equal(found, ev.DataAccess("load", 0x1003, None, 2))
    bits = Bits().add(0, 2).add(2, 2).add(0, 2).add(0, 2).add(0x80, 32)
    found = _access(DataLayout(no_address=True), bits)
    check_equal(found, ev.DataAccess("store", None, 0x80, 1))


def test_data_csr_access() -> None:
    """Lê CSR com e sem operando."""
    bits = Bits().add(2, 2).add(0b0100, 4).add(0, 2).add(0, 2).add(5, 8)
    bits.add(0x300 >> 6, 6).add(0, 2).add(7, 8).add(0x300, 6)
    found = _access(DataLayout(), bits)
    check_equal(found, ev.DataAccess("csr", 0x300, 5, 0, 7))
    # Um CSR só de leitura não tem operando.
    bits = Bits().add(2, 2).add(0b0101, 4).add(0, 2).add(0, 2).add(5, 8)
    bits.add(0xC00 >> 6, 6).add(0xC00, 6)
    found = _access(DataLayout(), bits)
    check_equal(found, ev.DataAccess("csr", 0xC00, 5, 0, None))
    bits = Bits().add(2, 2).add(0b0110, 4).add(0, 1).add(0xC, 6).add(1, 6)
    found = _access(DataLayout(no_data=True), bits)
    check_equal(found, ev.DataAccess("csr", 0x301, None, 0))


def test_data_atomic_and_failures() -> None:
    """Lê atômica e falhas condicionais."""
    bits = Bits().add(2, 2).add(0b1001, 4).add(2, 2).add(0, 2).add(0, 2)
    bits.add(3, 8).add(0, 2).add(9, 8).add(0x400, 32)
    found = _access(DataLayout(), bits)
    check_equal(found, ev.DataAccess("atomic", 0x1000, 9, 4, 3))
    bits = Bits().add(2, 2).add(0b0111, 4).add(2, 2).add(0, 2).add(0, 2)
    bits.add(3, 8).add(0x400, 32)
    found = _access(DataLayout(), bits)
    check_equal(found, ev.DataAccess("cas-failure", 0x1000, None, 4, 3))
    bits = Bits().add(2, 2).add(0b1111, 4).add(2, 2).add(0, 1).add(4, 32)
    found = _access(DataLayout(no_data=True), bits)
    check_equal(found, ev.DataAccess("cas-failure", 16, None, 4))


def test_data_split_load() -> None:
    """Junta pedido e resposta."""
    decoder = DataDecoder(DataLayout(lrid_width=2))
    request = Bits().add(0, 2).add(0, 2).add(2, 2).add(1, 2).add(0, 1)
    request.add(0x400, 32)
    value = int.from_bytes(request.payload(), "little")
    check_equal(decoder.feed(value, 8 * len(request.payload())), None)
    answer = Bits().add(3, 2).add(2, 2).add(1, 2).add(2, 2).add(42, 32)
    value = int.from_bytes(answer.payload(), "little")
    found = decoder.feed(value, 8 * len(answer.payload()))
    check_equal(found, ev.DataAccess("load", 0x1000, 42, 4))
    error = Bits().add(3, 2).add(2, 2).add(1, 2).add(0, 2)
    found = decoder.feed(int.from_bytes(error.payload(), "little"), 8)
    check_equal(found, ev.DataAccess("load", None, None, 4))


def test_data_split_atomic_of_the_old_header_is_refused() -> None:
    """Recusa o que não suporta."""
    with pytest.raises(ValueError, match="split atomic"):
        _access(DataLayout(legacy=True), Bits().add(7, 3).add(0, 5))


@pytest.mark.parametrize(
    ("extensions", "lsb"),
    [
        ([], 2),
        (["M"], 2),
        (["C"], 1),
        (["zca"], 1),
        (["Zcb"], 1),
        (["Zce"], 1),
    ],
)
def test_address_lsb_follows_the_compressed_extension(
    tmp_path: Path, extensions: list[str], lsb: int
) -> None:
    """`iaddress_lsb_p` é 1 com a `Zca` e 2 sem ela."""
    platform = tmp_path / "platform.yaml"
    platform.write_text(
        yaml.safe_dump({"core": {"extensions": extensions}}), encoding="utf-8"
    )
    found = from_settings(load_settings(platform), 32)
    check_equal(found.address_lsb, lsb)


def test_decode_without_compressed_instructions() -> None:
    """Sem a `Zca` o endereço do pacote é deslocado de 2 bits."""
    # addi a0, x0, 1; ebreak
    program = Program([(BASE, words(0x0513, 0x0010, 0x0073, 0x0010))])
    start = Bits().add(3, 2).add(0, 2).add(1, 1).add(3, 2).add(BASE >> 2, 30)
    end = Bits().add(2, 2).add(1, 30).add(0, 1).add(0, 1).add(0, 1).add(0, 8)
    settings = settings_from({})._replace(compressed=False)
    found = decode(start.packet() + end.packet(), program, settings, {})
    pcs = [e.pc - BASE for e in found if isinstance(e, ev.Retired)]
    check_equal(pcs, [0, 4])


def test_context_width_comes_from_the_platform() -> None:
    """A sincronização leva o contexto que a plataforma declara."""
    settings = settings_from({"DBG_TRACE_CONTEXT_BITS": 32})
    check_equal(from_settings(settings, 32).context_width, 32)
    check_equal(from_settings(settings_from({}), 32).context_width, 0)
    program = Program([(BASE, words(0x9002))])
    start = Bits().add(3, 2).add(0, 2).add(1, 1).add(3, 2).add(0x1234, 32)
    start.add(BASE >> 1, 31)
    found = list(decode(start.packet(), program, settings, {}))
    check_equal(found[0], ev.Context(3, 0x1234, None))
    check_equal(found[1], ev.Retired(BASE))


def _support_packet(*modes: int) -> Bits:
    """Um pacote de apoio padrão sem modos de instrução."""
    bits = Bits().add(3, 2).add(3, 2).add(1, 1).add(0, 2).add(0, 2)
    bits.add(0, 8).add(0, 3).add(0, 2).add(0, 3).add(0, 4).add(0, 3)
    bits.add(0, 3).add(1, 1).add(0, 1)
    for mode in modes:
        bits.add(mode, 1)
    return bits


def _typed(bits: Bits, kind: int) -> bytes:
    """Encapsula com um bit de `type` antes da carga."""
    body = Bits().add(kind, 1).add(bits.value, bits.width).add(0, 7)
    body.width -= 7
    data = body.payload()
    return len(data).to_bytes(1, "little") + data


@pytest.mark.parametrize(
    ("modes", "packet", "access"),
    [
        (
            (0, 0, 0, 0, 0),
            Bits().add(2, 3).add(2, 2).add(0, 2).add(1, 2).add(0x1234, 16),
            ev.DataAccess("store", 0x1000, 0x1234, 4),
        ),
        (
            (1, 1, 0, 0, 0),
            Bits().add(0, 2).add(2, 2).add(2, 2).add(0, 2).add(0x80, 32),
            ev.DataAccess("store", None, 0x80, 4),
        ),
        (
            (1, 0, 1, 0, 0),
            Bits().add(0, 2).add(2, 2).add(2, 2).add(0, 1),
            ev.DataAccess("store", 0x1000, None, 4),
        ),
    ],
    ids=["version-2.0", "no-address", "no-data"],
)
def test_data_modes_come_from_the_support_packet(
    modes: tuple[int, ...], packet: Bits, access: ev.DataAccess
) -> None:
    """O formato dos dados é o que o pacote de apoio informa."""
    if access.address is not None:
        packet.add(0x400, 32)
    program = Program([(BASE, words(0x9002))])
    data = _typed(_support_packet(*modes), 0) + _typed(packet, _DATA_TYPE)
    settings = settings_from({"DBG_TRACE_DATA": True})
    check_equal(list(decode(data, program, settings, {})), [access])


@pytest.mark.parametrize("diff", [1, 3])
def test_data_full_modes_ignore_the_previous_values(diff: int) -> None:
    """Com `full_daddress` e `full_data` nada se soma ao anterior."""
    layout = DataLayout(full_daddress=True, full_data=True)
    decoder = DataDecoder(layout)
    for value, address in ((0x11, 0x400), (0x22, 0x401)):
        bits = Bits().add(0, 2).add(2, 2).add(2, 2).add(diff, 2).add(0, 2)
        bits.add(value, 8).add(address, 32)
        payload = bits.payload()
        found = decoder.feed(
            int.from_bytes(payload, "little"), 8 * len(payload)
        )
        check_equal(found, ev.DataAccess("store", address << 2, value, 4))


def test_a_table_jump_is_inferred_from_the_elf(tmp_path: Path) -> None:
    """O `__jvt_base$` diz onde a tabela do `cm.jalt` está."""
    # cm.jalt 32, um c.nop, um `ret` e a entrada 32 da tabela.
    code = words(0xA002 | (32 << 2), 0x0001, 0x8082, 0x0001)
    code += (BASE + 4).to_bytes(4, "little")
    elf = write_elf(tmp_path / "table.elf", code)
    unknown = load_program(elf)
    check_equal(unknown.instruction(BASE).kind, Kind.TABLE_JUMP)
    add_symbol(elf, b"__jvt_base$", BASE + 8 - 4 * 32)
    found = load_program(elf).instruction(BASE)
    check_equal(
        (found.kind, found.offset, found.is_call), (Kind.JUMP, 4, True)
    )
    walker = Walker(load_program(elf), EncoderParameters())
    walker.cursor.pc = BASE
    check_false(walker.step(None))
    check_equal(walker.cursor.pc, BASE + 4)
    walker = Walker(unknown, EncoderParameters())
    walker.cursor.pc = BASE
    with pytest.raises(ValueError, match="jump table"):
        walker.step(None)


def test_an_implicit_return_stays_out_of_the_target_cache() -> None:
    """O cache só guarda o destino de salto não inferível."""
    # c.jal para o `ret` em BASE + 4; a volta é BASE + 2.
    program = Program([(BASE, words(0x2011, 0x0001, 0x8082))])
    parameters = EncoderParameters(
        implicit_return=True,
        return_stack_size=1,
        jump_target_cache=True,
        cache_size=2,
    )
    walker = Walker(program, parameters)
    walker.cursor.pc = BASE
    walker.arrive()
    walker.step(None)
    walker.step(None)
    check_equal(walker.cursor.pc, BASE + 2)
    with pytest.raises(ValueError, match="empty"):
        walker.cache.lookup(walker.cache.index(BASE + 2))


def _recursion() -> tuple[Decoder, Synchronization]:
    """Uma recursão mais funda que a pilha de duas entradas."""
    # BASE: c.jal para a função; BASE + 2: c.nop, c.ebreak.
    # Função em BASE + 8: desvio de saída, c.jal para ela mesma e
    # `ret`, que é também onde cada chamada volta.
    code = words(0x2021, 0x0001, 0x9002, 0x0001, 0xC111, 0x3FFD, 0x8082)
    parameters = EncoderParameters(implicit_return=True, return_stack_size=1)
    decoder = Decoder(Program([(BASE, code)]), parameters)
    return decoder, Synchronization(0, address=BASE >> 1)


def _retired(events: list[ev.Event]) -> list[int]:
    """Os deslocamentos das instruções retiradas."""
    return [e.pc - BASE for e in events if isinstance(e, ev.Retired)]


# Três níveis pela metade tomada do desvio e o quarto pela saída.
_DESCENT = [0, 8, 10, 8, 10, 8, 10, 8]
# O pacote do retorno não previsto, que cai no mesmo endereço (12).
_UNPREDICTED = Report(
    address=6, branches=4, branch_map=0b0111, irreport=True, irets=2
)


def test_a_return_past_the_stack_is_not_taken_for_the_predicted_one() -> None:
    """A parada provisória segue até o retorno com a pilha vazia."""
    decoder, start = _recursion()
    events = decoder.feed(start) + decoder.feed(_UNPREDICTED)
    events += decoder.feed(Report(address=-5))
    check_equal(_retired(events), [*_DESCENT, 12, 12, 12, 12, 2])


def test_a_trap_keeps_the_stop_at_the_predicted_return() -> None:
    """Um formato 3 em seguida confirma a parada."""
    decoder, start = _recursion()
    events = decoder.feed(start) + decoder.feed(_UNPREDICTED)
    trap = Synchronization(1, cause=11, handler=True, address=(BASE + 4) >> 1)
    events += decoder.feed(trap)
    check_equal(_retired(events), [*_DESCENT, 12, 12, 4])


def _predicted_run() -> tuple[Decoder, list[ev.Event]]:
    """33 vezes `c.beqz a0, +4`, dois `c.ebreak` e a sincronização."""
    code = words(*[0xC111] * 33, 0x9002, 0x9002)
    found = from_settings(settings_from({"DBG_TRACE_BPRED_BITS": 6}), 32)
    decoder = Decoder(Program([(BASE, code)]), found)
    start = Synchronization(0, branch=1, address=BASE >> 1)
    return decoder, decoder.feed(start)


def test_a_reported_address_on_a_predicted_branch_keeps_the_prediction() -> (
    None
):
    """Com `addr`, o desvio do endereço segue a previsão."""
    decoder, _ = _predicted_run()
    report = Report(
        predicted_count=0, branch_format=2, address=62 >> 1, notify=True
    )
    check_equal(_retired(decoder.feed(report))[-1], 62)
    events = decoder.feed(Report(branches=1, branch_map=1, address=6 >> 1))
    check_equal(_retired(events), [64, 66, 68])


def test_a_reported_address_on_a_mispredicted_branch_takes_the_other_way() -> (
    None
):
    """Com `addr-fail`, o desvio do endereço sai ao contrário."""
    decoder, _ = _predicted_run()
    decoder.walker.predictor.update(BASE + 64, True)
    report = Report(
        predicted_count=0, branch_format=3, address=64 >> 1, notify=True
    )
    check_equal(_retired(decoder.feed(report))[-1], 64)
    events = decoder.feed(Report(address=4 >> 1))
    check_equal(_retired(events), [66, 68])


def test_csr_of_a_64_bit_hart_has_wider_lengths() -> None:
    """Em RV64 `data_len` e `op_len` têm 3 bits e o CSR 8 bytes."""
    decoder = DataDecoder(DataLayout(data_width=64, xlen=64))
    bits = Bits().add(2, 2).add(0b0100, 4).add(0, 2).add(7, 3)
    bits.add(0x1122334455667788, 64).add(0x300 >> 6, 6).add(0, 3)
    bits.add(0xFF, 8).add(0x300, 6)
    found = decoder.feed(bits.value, bits.width)
    check_equal(
        found,
        ev.DataAccess("csr", 0x300, 0x1122334455667788, 0, 2**64 - 1),
    )
    bits = Bits().add(2, 2).add(0b0101, 4).add(3, 2).add(0, 3).add(1, 8)
    bits.add(0xC00 >> 6, 6).add(0xC00, 6)
    found = decoder.feed(bits.value, bits.width)
    check_equal(
        found, ev.DataAccess("csr", 0xC00, 0x1122334455667789, 0, None)
    )


def test_csr_width_follows_the_program() -> None:
    """O `decode` de um ELF de 64 bits lê CSRs de 64 bits."""
    program = Program([(BASE, words(0x9002))], xlen=64)
    bits = Bits().add(2, 2).add(0b0101, 4).add(0, 2).add(4, 3)
    bits.add(0x1_0000_0000, 40).add(0xC00 >> 6, 6).add(0xC00, 6)
    settings = settings_from({"DBG_TRACE_DATA": True})
    found = list(decode(_typed(bits, _DATA_TYPE), program, settings, {}))
    check_equal(found, [ev.DataAccess("csr", 0xC00, 0x1_0000_0000, 0, None)])


@pytest.mark.parametrize(
    ("subformat", "access"),
    [
        (0b1001, ev.DataAccess("atomic", None, 9, 4, 3)),
        (0b0111, ev.DataAccess("cas-failure", None, None, 4, 3)),
    ],
    ids=["atomic", "cas-failure"],
)
def test_data_atomic_without_address(
    subformat: int, access: ev.DataAccess
) -> None:
    """Com `noaddr` não há `data_len` nem endereço."""
    bits = Bits().add(2, 2).add(subformat, 4).add(2, 2).add(0, 2).add(0, 2)
    bits.add(3, 8)
    if access.value is not None:
        bits.add(access.value, 32)
    decoder = DataDecoder(DataLayout(no_address=True))
    check_equal(decoder.feed(bits.value, bits.width), access)


@pytest.mark.parametrize(
    "code",
    [
        # auipc x0, 0x1; ebreak
        words(0x00001017, 0x00100073),
        # auipc x0, 0x1; mret
        words(0x00001017, 0x30200073),
        # lui ra, 0x1; cm.popret {ra}, 16
        words(0x000010B7, 0xBE42),
    ],
    ids=["ebreak", "mret", "cm.popret"],
)
def test_only_a_register_jump_is_sequential(code: bytes) -> None:
    """Trap, retorno de trap e `cm.popret` vão ao endereço informado."""
    walker = Walker(
        Program([(BASE, code), (0x100, words(0x9002))]),
        EncoderParameters(sequential_jump=True),
    )
    walker.cursor.pc = BASE + 4
    walker.cursor.last_pc = BASE
    walker.cursor.address = 0x100
    check(walker.step(None))
    check_equal(walker.cursor.pc, 0x100)


@pytest.mark.parametrize(("disabled", "kept"), [(False, 0), (True, 1)])
def test_a_synchronization_empties_the_target_cache(
    disabled: bool, kept: int
) -> None:
    """A sincronização invalida o cache, como o preditor."""
    parameters = EncoderParameters(
        jump_target_cache=True, cache_size=2, resync_disabled=disabled
    )
    decoder = Decoder(Program([(BASE, words(0x9002))]), parameters)
    start = Synchronization(0, address=BASE >> 1)
    decoder.feed(start)
    decoder.walker.cache.update(BASE)
    decoder.feed(Synchronization(1, handler=True, address=BASE >> 1))
    index = decoder.walker.cache.index(BASE)
    if kept:
        check_equal(decoder.walker.cache.lookup(index), BASE)
        return
    with pytest.raises(ValueError, match="empty"):
        decoder.walker.cache.lookup(index)


def test_a_timestamp_without_a_width_is_refused() -> None:
    """`extend` com carimbo de largura 0 é um pacote malformado."""
    with pytest.raises(ValueError, match="time-bytes"):
        list(packets(bytes([0x81, 0x00]), Framing()))


def test_a_jump_to_itself_at_the_top_of_memory_stops() -> None:
    """O destino é cortado na largura antes de comparar com o PC."""
    # jalr x0, x0, -4
    top = 0xFFFFFFFC
    program = Program([(top, words(0xFFC00067))])
    walker = Walker(program, EncoderParameters())
    walker.cursor.pc = top
    check(walker.step(None))
    check_equal(walker.cursor.pc, top)


def test_a_sequential_jump_wraps_to_the_address_width() -> None:
    """Um `lui` com o bit 31 não dá um endereço negativo."""
    # lui ra, 0x80000; jalr x0, 0(ra)
    program = Program([(BASE, words(0x800000B7, 0x00008067))])
    walker = Walker(program, EncoderParameters(sequential_jump=True))
    walker.cursor.pc = BASE + 4
    walker.cursor.last_pc = BASE
    # O destino não tem código: o passo sem chegada só corta o PC.
    check_false(walker.step(None, trap=True))
    check_equal(walker.cursor.pc, 0x80000000)
