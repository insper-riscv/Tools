"""Testes do que os dois protocolos de trace têm em comum."""

import socket
import threading
from pathlib import Path

import pytest
from trace_support import BASE, FakeBus, words, write_elf

from riscv_tools import trace_common as tc
from riscv_tools.cli import main
from riscv_tools.trace_common.lines import parse
from riscv_tools.trace_common.protocols import PACKAGES, decoder
from riscv_tools.trace_common.report import as_json, as_text
from riscv_tools.trace_common.settings import settings_from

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
    found = tc.decode(BASE, word)
    assert (found.kind, found.offset, found.size) == (kind, offset, size)


def test_calls_returns_and_upper_immediates() -> None:
    assert tc.decode(0, 0x000080E7).is_call
    assert tc.decode(0, 0x9502).is_call
    assert tc.decode(0, 0x8082).is_return
    assert tc.decode(0, 0xBE42).is_return
    assert tc.decode(0, 0xA082).is_call
    # `jalr ra, 0(t0)` troca de corrotina: nem chamada nem retorno.
    swap = tc.decode(0, 0x000280E7)
    assert not swap.is_call
    assert not swap.is_return
    auipc = tc.decode(0, 0x12345297)
    assert (auipc.upper, auipc.rd, auipc.offset) == ("auipc", 5, 0x12345000)
    lui = tc.decode(0, 0x7501)
    assert (lui.upper, lui.rd, lui.offset) == ("lui", 10, -0x20000)


def test_program_reads_the_executable_segment(tmp_path: Path) -> None:
    elf = write_elf(tmp_path / "a.elf", words(0x9002, 0x30200073))
    program = tc.load_program(elf)
    assert program.xlen == 32
    assert program.instruction(BASE + 2).kind is tc.Kind.TRAP_RETURN
    with pytest.raises(ValueError, match="no code at"):
        program.instruction(BASE + 6)


@pytest.mark.parametrize(
    "content",
    [b"text", b"\x7fELF\x01\x02" + bytes(60), b"\x7fELF\x01\x01"],
)
def test_program_refuses_a_bad_file(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "a.elf").write_bytes(content)
    with pytest.raises(ValueError, match="a.elf"):
        tc.load_program(tmp_path / "a.elf")


def test_settings_come_from_the_core_parameters(tmp_path: Path) -> None:
    platform = tmp_path / "platform.yaml"
    platform.write_text(
        "core:\n  parameters:\n    DBG_TRACE: true\n"
        "    DBG_TRACE_FORMAT: ntrace\n    DBG_TRACE_RAM_KB: 8\n"
        "    MUL_IMPL: DSP\n",
        encoding="utf-8",
    )
    found = tc.load_settings(platform)
    assert (found.enabled, found.protocol, found.ram_kb) == (
        True,
        "NTRACE",
        8,
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("DBG_TRACE", 1),
        ("DBG_TRACE_SINK", "UART"),
        ("DBG_TRACE_RAM_KB", 3),
        ("DBG_TRACE_PIB_WIDTH", 3),
        ("DBG_TRACE_BPRED_BITS", 8),
        ("DBG_TRACE_TIME_BITS", True),
        ("DBG_TRACE_TYPO", 0),
    ],
)
def test_settings_refuse_a_bad_value(name: str, value: object) -> None:
    with pytest.raises(ValueError, match=name):
        settings_from({name: value})


def test_control_configures_starts_and_stops() -> None:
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
    # Modo 3, E-Trace, sincronização por pacotes.
    assert bus.registers[0x1000] == 0x00410031
    assert bus.registers[0x1008] == 1 << 4
    assert bus.registers[0x1010] == 0x00080002
    control.start(stop_on_wrap=True)
    assert bus.registers[0x1000] & 0b111 == 0b111
    assert bus.registers[0x2000] & ~0b1000 == 0x103
    control.stop()
    assert bus.registers[0x1000] & 0b110 == 0
    assert not bus.registers[0x2000] & 0b10


def test_control_options_choose_mode_and_optimizations() -> None:
    bus = FakeBus(0, 0x2000)
    control = tc.TraceControl(bus, 0, 0x2000)
    settings = settings_from({"DBG_TRACE_FORMAT": "NTRACE"})
    control.configure(
        settings,
        {"mode": "btm", "sequential-jump": "true", "all-jumps": "false"},
    )
    assert bus.registers[0] == 0x01410031
    assert bus.registers[0x8] == 1 << 2
    with pytest.raises(ValueError, match="unknown trace option"):
        control.configure(settings, {"fast": "true"})
    btm = settings_from(
        {"DBG_TRACE_FORMAT": "NTRACE", "DBG_TRACE_NTRACE_MODE": "BTM"}
    )
    with pytest.raises(ValueError, match="no htm mode"):
        control.configure(btm, {"mode": "htm"})


def test_control_configures_an_ntrace_history_mode() -> None:
    bus = FakeBus(0, 0x2000)
    settings = settings_from({"DBG_TRACE_FORMAT": "NTRACE"})
    tc.TraceControl(bus, 0, 0x2000).configure(settings)
    assert bus.registers[0] == 0x01410061


@pytest.mark.parametrize(
    ("pointer", "expected", "wrapped"),
    [(8, [1, 2], False), (9, [3, 4, 1, 2], True)],
)
def test_control_collects_oldest_first(
    pointer: int, expected: list[int], wrapped: bool
) -> None:
    bus = FakeBus(0x1000, 0x2000, size=16)
    bus.sram = [1, 2, 3, 4]
    bus.registers[0x2020] = pointer
    data, found = tc.TraceControl(bus, 0x1000, 0x2000).collect()
    assert data == b"".join(w.to_bytes(4, "little") for w in expected)
    assert found is wrapped


def test_openocd_bus_speaks_the_tcl_protocol() -> None:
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
    assert bus.read32(0x10) == 42
    bus.write32(0x10, 3)
    with pytest.raises(OSError, match="no target"):
        bus.read32(0)
    bus.close()
    worker.join()
    server.close()
    assert b"read_memory 0x10 32 1" in seen[0]
    assert b"write_memory 0x10 32 0x3" in seen[1]


def test_addr2line_output_and_reports(tmp_path: Path) -> None:
    text = "0x80000000\nmain\n/src/a.c:7 (discriminator 1)\n"
    locations = parse(text + "0x80000002\n??\n??:?\n")
    assert locations[BASE] == tc.Location("/src/a.c", 7, "main")
    assert locations[BASE + 2].line == 0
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
    assert rows[0] == "0x80000000  /src/a.c:7  main"
    assert "epc=0x80000000" in rows[1]
    assert rows[2] == "-- trace lost: overflow"
    assert rows[3] == "-- trap cause=- value=0x0 epc=-"
    assert "time=5" in rows[4]
    assert "load address=0x10" in rows[5]
    first = as_json(events, locations, program)[0]
    assert '"insn": 32898' in first
    assert '"line": 7' in first


def test_locate_without_addresses_runs_nothing(tmp_path: Path) -> None:
    assert tc.locate(tmp_path / "a.elf", [], "missing") == {}


def test_missing_protocol_package_is_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(PACKAGES, "NTRACE", "riscv_tools.absent")
    with pytest.raises(ValueError, match="no decoder"):
        decoder("NTRACE")


def test_cli_reports_a_bad_option(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    elf = write_elf(tmp_path / "a.elf", words(0x8082))
    argv = ["riscv-tools", "trace", "decode", "--elf", str(elf)]
    argv += ["--input", str(elf), "--option", "broken"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 2
    assert "trace:" in capsys.readouterr().err
