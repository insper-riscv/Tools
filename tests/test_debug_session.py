"""A sessão de depuração, com plataforma, scripts e linha de comando."""

import socket
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import pytest
from debug_support import DEBUG_ARGS, write_debug_platform
from support import check, check_equal, check_in, check_not_in

from riscv_tools import debug_session
from riscv_tools.debug_session import Link, Ports, Region, SessionOptions
from riscv_tools.process import NO_LIMIT, run_tool

_PERIPHERALS = """\
peripherals:
  UART:
    base: 0xC0000000
    size: 1K
"""


def _platform(folder: Path) -> Path:
    """Grava a plataforma dos testes."""
    return write_debug_platform(folder, "M, Zicsr, U", "28K", _PERIPHERALS)


def _elf(folder: Path, entry: int = 0x1000) -> Path:
    """Grava o header de um ELF32, o bastante para ler a sua entrada."""
    path = folder / "program.elf"
    header = b"\x7fELF\x01\x01\x01" + bytes(17)
    path.write_bytes(header + entry.to_bytes(4, "little") + bytes(8))
    return path


def test_the_platform_gives_the_march_and_the_map(tmp_path: Path) -> None:
    """`-march`, os privilégios e as regiões vêm do YAML."""
    target = debug_session.from_platform(_platform(tmp_path))
    check_equal(target.march, "rv32im_zicsr")
    check_equal(target.privileges, "mu")
    check_in(Region(0x1000, 0x7000), target.memories)
    check_in(Region(0x40000000, 0x10000), target.memories)
    check_equal(target.peripherals, (Region(0xC0000000, 0x400),))


def test_spike_leaves_out_the_memory_under_its_debug_module() -> None:
    """A memória de boot sai, e vizinhas se unem em páginas inteiras."""
    memories = (
        Region(0x40000000, 0x10),
        Region(0x0, 0x1000),
        Region(0x2000, 0x1000),
        Region(0x1000, 0x1000),
    )
    check_equal(
        debug_session.spike_regions(memories),
        [
            (0x1000, 0x2000),
            (0x40000000, 0x1000),
        ],
    )


def test_spike_refuses_a_memory_across_its_debug_module() -> None:
    """Uma região sobreposta em parte não pode ficar de fora."""
    with pytest.raises(ValueError, match="remote-bitbang"):
        debug_session.spike_regions((Region(0x0, 0x10000),))


def test_the_openocd_script_stays_on_the_loopback(tmp_path: Path) -> None:
    """Sem telnet nem servidor Tcl, com semihosting de uma só pasta."""
    text = debug_session.openocd_config(
        Ports(1234, 4321), semihosting_dir=tmp_path
    )
    check_in("remote_bitbang port 1234", text)
    check_in("gdb port 4321", text)
    check_in("bindto 127.0.0.1", text)
    check_in("telnet port disabled", text)
    check_in("tcl port disabled", text)
    check_in("arm semihosting enable", text)
    check_in(f"arm semihosting_basedir {{{tmp_path}}}", text)


def test_a_board_adapter_replaces_remote_bitbang(tmp_path: Path) -> None:
    """O script da placa é carregado com source, sem semihosting."""
    text = debug_session.openocd_config(Ports(), adapter=tmp_path / "de0.cfg")
    check_in(f"source {{{tmp_path / 'de0.cfg'}}}", text)
    check_not_in("remote_bitbang", text)
    check_not_in("semihosting", text)


def test_a_path_that_breaks_the_tcl_quoting_is_refused(
    tmp_path: Path,
) -> None:
    """Uma chave no nome de uma pasta injetaria comandos do OpenOCD."""
    with pytest.raises(ValueError, match="cannot be written"):
        debug_session.openocd_config(
            Ports(), semihosting_dir=tmp_path / "a}; shutdown; {"
        )


def test_the_gdb_script_has_the_map_and_loads(tmp_path: Path) -> None:
    """Memórias, periféricos de 32 bits, o script extra e `load`."""
    target = debug_session.from_platform(_platform(tmp_path))
    lines = debug_session.gdb_commands(
        target, Ports(), extra=(tmp_path / "libs.gdb",)
    ).splitlines()
    check_in("mem 0x1000 0x8000 rw", lines)
    check_in("mem 0xc0000000 0xc0000400 rw 32", lines)
    check_in(f"source {tmp_path / 'libs.gdb'}", lines)
    check_equal(lines[-2:], ["target extended-remote 127.0.0.1:3333", "load"])
    quiet = debug_session.gdb_commands(target, Ports(), load=False)
    check_not_in("load", quiet.splitlines())


def test_spike_waits_halted_on_the_map(tmp_path: Path) -> None:
    """O comando leva o march, as páginas e a entrada."""
    target = debug_session.from_platform(_platform(tmp_path))
    elf = _elf(tmp_path, 0x1004)
    command = debug_session.spike_debug_command(
        SessionOptions(elf, tmp_path), target, debug_session.elf_entry(elf)
    )
    check_in("--isa=rv32im_zicsr", command)
    check_in("--priv=mu", command)
    check_in("-m0x1000:0x7000,0x40000000:0x10000", command)
    check_in("--pc=0x1004", command)
    check_in("--halted", command)
    check_in("--rbb-port=9824", command)


def test_a_file_that_is_no_elf_is_refused(tmp_path: Path) -> None:
    """A entrada só é lida de um ELF little-endian."""
    path = tmp_path / "program.bin"
    path.write_bytes(bytes(32))
    with pytest.raises(ValueError, match="ELF"):
        debug_session.elf_entry(path)


def test_a_taken_port_stops_the_session(tmp_path: Path) -> None:
    """A sessão nunca se conecta ao servidor de outra pessoa."""
    target = debug_session.from_platform(_platform(tmp_path))
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen(1)
        port = int(other.getsockname()[1])
        check(debug_session.port_in_use(port))
        options = SessionOptions(
            _elf(tmp_path),
            tmp_path / "out",
            link=Link(ports=Ports(9824, port)),
        )
        with (
            pytest.raises(RuntimeError, match="already in use"),
            debug_session.running(options, target),
        ):
            pass


def test_the_rust_module_is_copied_into_the_crate(tmp_path: Path) -> None:
    """O módulo tem a chamada da especificação."""
    path = debug_session.write_rust_module(tmp_path / "src")
    text = path.read_text(encoding="utf-8")
    check_equal(path.name, "semihosting.rs")
    check_in('"slli x0, x0, 0x1f"', text)
    check_in('"srai x0, x0, 7"', text)


def _cli(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Executa o `riscv-tools` em uma pasta."""
    return run_tool(
        [sys.executable, "-m", "riscv_tools.cli", "--root", root, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=NO_LIMIT,
    )


def test_files_only_writes_the_scripts(tmp_path: Path) -> None:
    """`debug --files-only` não precisa de ferramenta da toolchain."""
    _platform(tmp_path)
    _elf(tmp_path)
    done = _cli(
        tmp_path,
        *DEBUG_ARGS,
        "--files-only",
    )
    check_equal(done.returncode, 0, done.stderr)
    openocd = (tmp_path / "build/debug/openocd.cfg").read_text("utf-8")
    check_in(f"semihosting_basedir {{{tmp_path}}}", openocd)
    check((tmp_path / "build/debug/gdbinit").is_file())


def test_a_missing_program_is_reported(tmp_path: Path) -> None:
    """O comando falha antes de iniciar qualquer coisa."""
    _platform(tmp_path)
    done = _cli(tmp_path, "debug", "none.elf", "--platform", "platform.yaml")
    check_equal(done.returncode, 1)
    check_in("is not a file", done.stderr)


@pytest.mark.parametrize("ports", [(0, 3333), (9824, 65536)])
def test_a_port_out_of_range_is_refused(ports: tuple[int, int]) -> None:
    """A porta 0 só faria a espera estourar."""
    with pytest.raises(ValueError, match="out of 1 to"):
        debug_session.Ports(*ports)


def test_a_gdb_script_path_cannot_add_a_command(tmp_path: Path) -> None:
    """Uma quebra de linha no nome viraria outro comando."""
    target = debug_session.from_platform(_platform(tmp_path))
    with pytest.raises(ValueError, match="GDB script"):
        debug_session.gdb_commands(
            target, Ports(), extra=(tmp_path / "a\nshell id",)
        )


@pytest.mark.parametrize(
    "content", [b"\x7fELF\x01\x01\x01\x00\x00\x00", b"\x7fELF\x03\x01"]
)
def test_a_cut_elf_has_no_entry(tmp_path: Path, content: bytes) -> None:
    """Um cabeçalho incompleto não dá o endereço 0."""
    path = tmp_path / "cut.elf"
    path.write_bytes(content)
    with pytest.raises(ValueError, match=r"cut\.elf"):
        debug_session.elf_entry(path)


@pytest.mark.parametrize(
    ("build", "message"),
    [
        (lambda: Link(target="Spike"), "unknown target"),
        (lambda: Link(ports=Ports(3333, 3333)), "same port"),
        (lambda: debug_session.openocd_config(Ports(), irlen=0), "irlen"),
    ],
    ids=["target", "ports", "irlen"],
)
def test_a_bad_choice_is_refused(
    build: Callable[[], object], message: str
) -> None:
    """Alvo, portas e `irlen` errados param antes dos servidores."""
    with pytest.raises(ValueError, match=message):
        build()


@pytest.mark.parametrize(
    "memories",
    [(), (Region(0x0, 0x1000),), (Region(0x2000, 0),)],
    ids=["none", "boot", "empty"],
)
def test_spike_needs_a_memory(memories: tuple[Region, ...]) -> None:
    """Sem memória o `-m` do Spike sairia vazio ou de tamanho 0."""
    with pytest.raises(ValueError, match="no memory"):
        debug_session.spike_regions(memories)


def test_adapter_and_gdb_script_follow_the_root(tmp_path: Path) -> None:
    """Caminhos relativos partem de `--root`, como o do programa."""
    _platform(tmp_path)
    _elf(tmp_path)
    done = _cli(
        tmp_path,
        *DEBUG_ARGS,
        "--files-only",
        "--adapter",
        "board.cfg",
        "--gdb-script",
        "libs.gdb",
    )
    check_equal(done.returncode, 0, done.stderr)
    openocd = (tmp_path / "build/debug/openocd.cfg").read_text("utf-8")
    check_in(f"source {{{tmp_path / 'board.cfg'}}}", openocd)
    gdbinit = (tmp_path / "build/debug/gdbinit").read_text("utf-8")
    check_in(f"source {tmp_path / 'libs.gdb'}", gdbinit)
