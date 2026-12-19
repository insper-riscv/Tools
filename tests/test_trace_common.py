"""Testes do que os dois protocolos de trace têm em comum."""

import socket
import threading
from collections.abc import Callable
from pathlib import Path

import pytest
import yaml
from support import check, check_equal, check_false
from trace_support import (
    BASE,
    FakeBus,
    add_attributes,
    words,
    write_elf,
    write_split_elf,
)

from riscv_tools import trace_common as tc
from riscv_tools.cli import main
from riscv_tools.trace_common import instruction
from riscv_tools.trace_common.lines import Location, parse
from riscv_tools.trace_common.program import Program
from riscv_tools.trace_common.protocols import PACKAGES, decoder
from riscv_tools.trace_common.report import as_json, as_text
from riscv_tools.trace_common.settings import settings_from
from riscv_tools.trace_compare.hw_trace import parse_hw_trace

# Codificações geradas pelo GNU as para RV32IMC_Zcmp_Zcmt.
_CASES = [
    (0x00000063, tc.Kind.BRANCH, 0, 4),
    (0x00C000EF, tc.Kind.JUMP, 12, 4),
    (0xFF5FF06F, tc.Kind.JUMP, -12, 4),
    (0x000080E7, tc.Kind.INDIRECT, 0, 4),
    (0x01000067, tc.Kind.JUMP, 16, 4),
    (0x30200073, tc.Kind.TRAP_RETURN, 0, 4),
    (0x70200073, tc.Kind.TRAP_RETURN, 0, 4),
    (0x00000073, tc.Kind.ENVIRONMENT, 0, 4),
    (0x2011, tc.Kind.JUMP, 4, 2),
    (0xBFF5, tc.Kind.JUMP, -4, 2),
    (0xC111, tc.Kind.BRANCH, 4, 2),
    (0xFD7D, tc.Kind.BRANCH, -2, 2),
    (0x8082, tc.Kind.INDIRECT, 0, 2),
    (0x9502, tc.Kind.INDIRECT, 0, 2),
    (0x9002, tc.Kind.ENVIRONMENT, 0, 2),
    (0xBE42, tc.Kind.INDIRECT, 0, 2),
    (0xB842, tc.Kind.OTHER, 0, 2),
    (0xA002, tc.Kind.TABLE_JUMP, 0, 2),
    (0x852E, tc.Kind.OTHER, 0, 2),
]


@pytest.mark.parametrize(("word", "kind", "offset", "size"), _CASES)
def test_decode(word: int, kind: tc.Kind, offset: int, size: int) -> None:
    """Classifica cada codificação."""
    found = tc.decode(BASE, word)
    check_equal((found.kind, found.offset, found.size), (kind, offset, size))


def test_calls_returns_and_upper_immediates() -> None:
    """Separa chamada, retorno, corrotina e `lui`/`auipc`."""
    check(tc.decode(0, 0x000080E7).is_call)
    check(tc.decode(0, 0x9502).is_call)
    check(tc.decode(0, 0x8082).is_return)
    check(tc.decode(0, 0xBE42).is_return)
    check(tc.decode(0, 0xA082).is_call)
    # `jalr ra, 0(t0)` troca de corrotina: nem chamada nem retorno.
    swap = tc.decode(0, 0x000280E7)
    check_false(swap.is_call)
    check_false(swap.is_return)
    auipc = tc.decode(0, 0x12345297)
    check_equal(
        (auipc.upper, auipc.rd, auipc.offset), ("auipc", 5, 0x12345000)
    )
    lui = tc.decode(0, 0x7501)
    check_equal((lui.upper, lui.rd, lui.offset), ("lui", 10, -0x20000))


def test_program_reads_the_executable_segment(tmp_path: Path) -> None:
    """Lê o código e recusa um endereço fora dele."""
    elf = write_elf(tmp_path / "a.elf", words(0x9002, 0x30200073))
    program = tc.load_program(elf)
    check_equal(program.xlen, 32)
    check_equal(program.instruction(BASE + 2).kind, tc.Kind.TRAP_RETURN)
    with pytest.raises(ValueError, match="no code at"):
        program.instruction(BASE + 6)


@pytest.mark.parametrize(
    "content",
    [b"text", b"\x7fELF\x01\x02" + bytes(60), b"\x7fELF\x01\x01"],
)
def test_program_refuses_a_bad_file(tmp_path: Path, content: bytes) -> None:
    """Recusa o que não é um ELF little-endian."""
    (tmp_path / "a.elf").write_bytes(content)
    with pytest.raises(ValueError, match=r"a\.elf"):
        tc.load_program(tmp_path / "a.elf")


def test_settings_come_from_the_core_parameters(tmp_path: Path) -> None:
    """Lê `DBG_TRACE_*` e ignora o resto."""
    platform = tmp_path / "platform.yaml"
    platform.write_text(
        "core:\n  parameters:\n    DBG_TRACE: true\n"
        "    DBG_TRACE_FORMAT: NTRACE\n    DBG_TRACE_RAM_KB: 8\n"
        "    MUL_IMPL: FPGA_DSP\n",
        encoding="utf-8",
    )
    found = tc.load_settings(platform)
    check_equal(
        (found.enabled, found.protocol, found.ram_kb),
        (
            True,
            "NTRACE",
            8,
        ),
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DBG_TRACE", 1),
        ("DBG_TRACE_SINK", "UART"),
        ("DBG_TRACE_RAM_KB", 3),
        ("DBG_TRACE_RAM_KB", 2048),
        ("DBG_TRACE_SINK", "SMEM"),
        ("DBG_TRACE_FORMAT", "ntrace"),
        ("DBG_TRACE_PIB_WIDTH", 3),
        ("DBG_TRACE_BPRED_BITS", 8),
        ("DBG_TRACE_TIME_BITS", True),
        ("DBG_TRACE_CONTEXT_BITS", 16),
        ("DBG_TRACE_TYPO", 0),
    ],
)
def test_settings_refuse_a_bad_value(name: str, value: object) -> None:
    """Recusa valor fora da faixa e nome errado."""
    with pytest.raises(ValueError, match=name):
        settings_from({name: value})


def test_settings_default_to_the_extension_table() -> None:
    """Sem a chave vale o padrão da tabela, e o teto é o dela."""
    found = settings_from({})
    check_equal((found.ram_kb, found.sink, found.pib_width), (4, "RAM", 0))
    check_equal(settings_from({"DBG_TRACE_RAM_KB": 1024}).ram_kb, 1024)


@pytest.mark.parametrize(
    ("parameters", "message"),
    [
        ({"DBG_TRACE_RAM_KB": 0}, "destino RAM"),
        ({"DBG_TRACE_RETURN_MODE": "FULL"}, "RETURN_STACK maior"),
        (
            {"DBG_TRACE_FORMAT": "NTRACE", "DBG_TRACE_CONTEXT_BITS": 32},
            "CONTEXT_BITS diferente de 0 exige",
        ),
    ],
)
def test_the_platform_file_follows_the_trace_rules(
    tmp_path: Path, parameters: dict[str, object], message: str
) -> None:
    """Os comandos de trace recusam o que a plataforma recusaria."""
    written = {"DBG_TRACE": True, **parameters}
    platform = tmp_path / "platform.yaml"
    platform.write_text(
        yaml.safe_dump({"core": {"parameters": written}}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match=message):
        tc.load_settings(platform)


def test_control_refuses_a_sink_in_system_memory() -> None:
    """O destino `SMEM` ainda não tem registradores aqui."""
    bus = FakeBus(0, 0x2000)
    settings = tc.TraceSettings()._replace(sink="SMEM")
    with pytest.raises(ValueError, match="SMEM"):
        tc.TraceControl(bus, 0, 0x2000).configure(settings)


@pytest.mark.parametrize(
    ("width", "mode"), [(0, 5), (1, 8), (4, 10), (16, 12)]
)
def test_control_sets_the_pib_mode_of_the_width(width: int, mode: int) -> None:
    """O modo do `PIB` sai da largura, sem tocar no divisor."""
    bus = FakeBus(0, 0x2000)
    bus.registers[0x2000] = 1 | (3 << 16)
    settings = settings_from(
        {"DBG_TRACE_SINK": "PIB", "DBG_TRACE_PIB_WIDTH": width}
    )
    tc.TraceControl(bus, 0, 0x2000, 0x3000).configure(settings)
    # O barramento falso soma o bit `empty` na leitura.
    check_equal(bus.registers[0x2000] & ~0b1000, 1 | (mode << 4) | (3 << 16))
    check_equal(bus.registers[0x3000], 3)


def test_control_configures_starts_and_stops() -> None:
    """Escreve modos, liga e desliga."""
    bus = FakeBus(0x1000, 0x2000)
    control = tc.TraceControl(bus, 0x1000, 0x2000)
    settings = settings_from(
        {
            "DBG_TRACE_DATA": True,
            "DBG_TRACE_BPRED_BITS": 4,
            "DBG_TRACE_TIME_BITS": 32,
        }
    )
    control.configure(settings)
    # Modo 6, E-Trace, sincronização por pacotes, sem contexto.
    check_equal(bus.registers[0x1000], 0x00410061)
    check_equal(bus.registers[0x1008], 1 << 4)
    check_equal(bus.registers[0x1010], 0x00080002)
    control.start(stop_on_wrap=True)
    check_equal(bus.registers[0x1000] & 0b111, 0b111)
    check_equal(bus.registers[0x2000] & ~0b1000, 0x103)
    control.stop()
    check_equal(bus.registers[0x1000] & 0b110, 0)
    check_false(bus.registers[0x2000] & 0b10)


def test_control_enables_the_context_the_platform_has() -> None:
    """Liga `trTeContext` quando os pacotes levam contexto."""
    bus = FakeBus(0, 0x2000)
    settings = settings_from({"DBG_TRACE_CONTEXT_BITS": 32})
    tc.TraceControl(bus, 0, 0x2000).configure(settings)
    check_equal(bus.registers[0], 0x00410261)


def test_control_options_choose_mode_and_optimizations() -> None:
    """Aplica as opções de `configure`."""
    bus = FakeBus(0, 0x2000)
    control = tc.TraceControl(bus, 0, 0x2000)
    settings = settings_from({"DBG_TRACE_FORMAT": "NTRACE"})
    control.configure(
        settings,
        {"mode": "btm", "sequential-jump": "true", "all-jumps": "false"},
    )
    check_equal(bus.registers[0], 0x01410031)
    check_equal(bus.registers[0x8], 1 << 2)
    with pytest.raises(ValueError, match="unknown trace option"):
        control.configure(settings, {"fast": "true"})
    btm = settings_from(
        {"DBG_TRACE_FORMAT": "NTRACE", "DBG_TRACE_NTRACE_MODE": "BTM"}
    )
    with pytest.raises(ValueError, match="no htm mode"):
        control.configure(btm, {"mode": "htm"})


def test_control_configures_an_ntrace_history_mode() -> None:
    """Usa o modo com histórico."""
    bus = FakeBus(0, 0x2000)
    settings = settings_from({"DBG_TRACE_FORMAT": "NTRACE"})
    tc.TraceControl(bus, 0, 0x2000).configure(settings)
    check_equal(bus.registers[0], 0x01410061)


@pytest.mark.parametrize(
    ("pointer", "expected", "wrapped"),
    [(8, [1, 2], False), (9, [3, 4, 1, 2], True)],
)
def test_control_collects_oldest_first(
    pointer: int, expected: list[int], wrapped: bool
) -> None:
    """Lê a RAM do byte mais antigo ao novo."""
    bus = FakeBus(0x1000, 0x2000, size=16)
    bus.sram = [1, 2, 3, 4]
    bus.registers[0x2020] = pointer
    data, found = tc.TraceControl(bus, 0x1000, 0x2000).collect()
    check_equal(data, b"".join(w.to_bytes(4, "little") for w in expected))
    check_equal(found, wrapped)


def test_openocd_bus_speaks_the_tcl_protocol() -> None:
    """Fala com o servidor Tcl."""
    server = socket.create_server(("localhost", 0))
    seen: list[bytes] = []

    def answer() -> None:
        connection, _ = server.accept()
        with connection:
            for reply in (b"0 0x2a", b"0 ", b"1 no target"):
                seen.append(connection.recv(4096))
                connection.sendall(reply + b"\x1a")

    worker = threading.Thread(target=answer)
    worker.start()
    bus = tc.OpenOcdBus(port=server.getsockname()[1])
    check_equal(bus.read32(0x10), 42)
    bus.write32(0x10, 3)
    with pytest.raises(OSError, match="no target"):
        bus.read32(0)
    bus.close()
    worker.join()
    server.close()
    check(b"read_memory 0x10 32 1" in seen[0])
    check(b"write_memory 0x10 32 0x3" in seen[1])


def test_addr2line_output_and_reports(tmp_path: Path) -> None:
    """Lê o `addr2line` e escreve a saída."""
    text = "0x80000000\nmain\n/src/a.c:7 (discriminator 1)\n"
    locations = parse(text + "0x80000002\n??\n??:?\n")
    check_equal(locations[BASE], tc.Location("/src/a.c", 7, "main"))
    check_equal(locations[BASE + 2].line, 0)
    program = tc.load_program(write_elf(tmp_path / "a.elf", words(0x8082)))
    events: list[tc.Event] = [
        tc.Retired(BASE),
        tc.Trap(3, False, 0, BASE),
        tc.Lost("overflow"),
        tc.Trap(None, None),
        tc.Context(3, 0, 5),
        tc.DataAccess("load", 0x10, 1, 4),
    ]
    rows = as_text(events, locations)
    check_equal(rows[0], "0x80000000  /src/a.c:7  main")
    check("epc=0x80000000" in rows[1])
    check_equal(rows[2], "-- trace lost: overflow")
    check_equal(rows[3], "-- trap cause=- value=0x0 epc=-")
    check("time=5" in rows[4])
    check("load address=0x10" in rows[5])
    first = as_json(events, locations, program)[0]
    check('"insn": 32898' in first)
    check('"line": 7' in first)


def test_locate_without_addresses_runs_nothing(tmp_path: Path) -> None:
    """Sem endereços não roda nada."""
    check_false(tc.locate(tmp_path / "a.elf", [], "missing"))


def test_missing_protocol_package_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Protocolo sem pacote é erro."""
    monkeypatch.setitem(PACKAGES, "NTRACE", "riscv_tools.absent")
    with pytest.raises(ValueError, match="no decoder"):
        decoder("NTRACE")


def test_cli_reports_a_bad_option(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Opção malformada sai com 2."""
    elf = write_elf(tmp_path / "a.elf", words(0x8082))
    argv = ["riscv-tools", "trace", "decode", "--elf", str(elf)]
    argv += ["--input", str(elf), "--option", "broken"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        main()
    check_equal(stop.value.code, 2)
    check("trace:" in capsys.readouterr().err)


def test_decode_ends_quietly_on_a_closed_pipe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pipe fechado não é erro."""

    class Closed:
        """Uma saída cujo leitor já saiu."""

        def __init__(self, descriptor: int) -> None:
            self.descriptor = descriptor

        def write(self, text: str) -> int:
            """Falha como um pipe fechado."""
            raise BrokenPipeError(len(text))

        def fileno(self) -> int:
            """Dá o descritor que será redirecionado."""
            return self.descriptor

    elf = write_elf(tmp_path / "a.elf", words(0x8082))
    (tmp_path / "trace.bin").write_bytes(b"")
    argv = ["riscv-tools", "trace", "decode", "--elf", str(elf)]
    argv += ["--input", str(tmp_path / "trace.bin")]
    monkeypatch.setattr("sys.argv", argv)
    with (tmp_path / "out").open("w") as out:
        monkeypatch.setattr("sys.stdout", Closed(out.fileno()))
        main()


def test_the_double_extension_takes_the_zcm_encoding() -> None:
    """Num programa com `D`, `0xA002` é um `c.fsdsp`, não um `cm.jt`."""
    check_equal(instruction.decode(0, 0xA002).kind, tc.Kind.TABLE_JUMP)
    found = instruction.decode(0, 0xA002, zcm=False)
    check_equal(found.kind, tc.Kind.OTHER)


@pytest.mark.parametrize(
    ("arch", "zcm"),
    [
        (b"rv32i2p1_m2p0_zca1p0_zcmt1p0", True),
        (b"rv64i2p1_m2p0_f2p2_d2p2_c2p0", False),
        (b"rv32i2p1_zca1p0_zcd1p0", False),
    ],
)
def test_the_elf_says_whether_it_has_zcm(
    tmp_path: Path, arch: bytes, zcm: bool
) -> None:
    """A arquitetura gravada no ELF decide a codificação."""
    path = write_elf(tmp_path / "a.elf", words(0x9002))
    add_attributes(path, arch)
    check_equal(tc.load_program(path).zcm, zcm)


def _of_another_machine(data: bytes) -> bytes:
    """Troca o `e_machine` pelo do x86-64."""
    return data[:18] + b"\x3e\x00" + data[20:]


def _cut(data: bytes) -> bytes:
    """Perde o fim do trecho executável."""
    return data[:-2]


@pytest.mark.parametrize(
    ("change", "message"),
    [(_of_another_machine, "not a RISC-V"), (_cut, "truncated")],
)
def test_program_refuses_a_foreign_or_cut_file(
    tmp_path: Path, change: Callable[[bytes], bytes], message: str
) -> None:
    """Outra arquitetura ou um trecho além do fim do arquivo."""
    path = write_elf(tmp_path / "a.elf", words(0x00000013))
    path.write_bytes(change(path.read_bytes()))
    with pytest.raises(ValueError, match=message):
        tc.load_program(path)


def test_program_refuses_a_cut_wide_instruction() -> None:
    """Uma instrução de 32 bits não cabe nos 2 bytes finais."""
    found = Program([(0, words(0x00000013)[:2])])
    with pytest.raises(ValueError, match="no code"):
        found.instruction(0)


def test_addr2line_keeps_a_path_with_spaces() -> None:
    """Só o discriminador sai da linha."""
    text = "0x10\nmain\n/src/Meu Projeto/main.c:7 (discriminator 1)\n"
    check_equal(
        parse(text)[0x10],
        Location("/src/Meu Projeto/main.c", 7, "main"),
    )


def test_compare_skips_the_events_of_a_decoded_trace(tmp_path: Path) -> None:
    """A saída do `trace decode` é lida pelo `trace-compare`."""
    path = tmp_path / "hw.jsonl"
    path.write_text(
        '{"event": "context", "privilege": 3}\n{"pc": 0, "insn": 19}\n',
        encoding="utf-8",
    )
    check_equal([r.pc for r in parse_hw_trace(path)], [0])


def test_the_jump_table_may_be_in_read_only_data(tmp_path: Path) -> None:
    """Com `--rosegment` a tabela do `cm.jalt` não está no código."""
    target = (BASE + 2).to_bytes(4, "little")
    code = words(0xA002 | (32 << 2), 0x8082)
    elf = write_split_elf(tmp_path / "a.elf", code, target, BASE + 0x1000)
    program = tc.load_program(elf)
    program.set_jvt(BASE + 0x1000 - 4 * 32)
    found = program.instruction(BASE)
    check_equal((found.kind, found.offset), (tc.Kind.JUMP, 2))
    with pytest.raises(ValueError, match="no code at"):
        program.instruction(BASE + 0x1000)


def test_only_the_attributes_say_the_architecture(tmp_path: Path) -> None:
    """Uma cadeia parecida nos dados não troca a arquitetura."""
    path = write_elf(tmp_path / "a.elf", words(0x9002))
    path.write_bytes(path.read_bytes() + b"rv32i2p1_d2p2\0")
    add_attributes(path, b"rv32i2p1_zca1p0_zcmt1p0")
    check(tc.load_program(path).zcm)


def test_stop_drains_the_funnel_before_the_sink() -> None:
    """O funil esvazia antes de o destino desligar, e volta a ligar."""
    bus = FakeBus(0x1000, 0x2000, funnel=0x3000)
    bus.registers[0x3000] = 0b11
    control = tc.TraceControl(bus, 0x1000, 0x2000, 0x3000)
    bus.registers[0x2000] = 0b11
    control.stop()
    order = [(a, v & 0b10) for a, v in bus.writes if a in (0x2000, 0x3000)]
    check_equal(order, [(0x3000, 0), (0x2000, 0), (0x3000, 2)])


@pytest.mark.parametrize("port", [0, 65536])
def test_openocd_bus_refuses_a_port_out_of_range(port: int) -> None:
    """A porta é recusada antes da conexão."""
    with pytest.raises(ValueError, match="out of 1 to"):
        tc.OpenOcdBus(port=port)


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--port", "0"),
        ("--port", "70000"),
        ("--te-base", "-4"),
        ("--sink-base", "-4"),
        ("--funnel-base", "-4"),
    ],
)
def test_cli_refuses_a_bad_target_argument(
    option: str,
    value: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Porta fora da faixa e endereço negativo param no analisador."""
    argv = ["riscv-tools", "trace", "stop", "--te-base", "0"]
    argv += ["--sink-base", "0", f"{option}={value}"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        main()
    check_equal(stop.value.code, 2)
    check(f"argument {option}: invalid" in capsys.readouterr().err)
