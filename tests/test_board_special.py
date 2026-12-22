"""DE10-Nano e MKR Vidor 4000, só por fixtures."""

from dataclasses import replace

import yaml
from board_support import FIXTURES, host
from multifpga_support import BOARDS

from riscv_tools.board import Request, select_board
from riscv_tools.board.doctor import FAIL, OK, WARN, Check, run_doctor
from riscv_tools.board.usb import parse_lsusb
from riscv_tools.board.usb_only import usb_only
from riscv_tools.jtag.hardware import parse_jtagconfig

BLASTER_II_COLD = "Bus 001 Device 007: ID 09fb:6010 Altera DE-SoC\n"
BLASTER_II_WARM = "Bus 001 Device 007: ID 09fb:6810 Altera DE-SoC\n"
VIDOR = "Bus 001 Device 004: ID 2341:8056 Arduino SA Arduino MKR Vidor 4000\n"


def _levels(checks: list[Check]) -> dict[str, str]:
    """Associa o nome de cada verificação ao seu nível."""
    return {c.name: c.level for c in checks}


def test_the_de10_nano_is_found_by_its_two_idcodes_and_cable() -> None:
    """No DE-SoC com HPS DAP e FPGA, a FPGA é o segundo dispositivo."""
    chosen = select_board(host("de10-nano"), Request(platform_board="auto"))
    assert chosen.board == "de10-nano", "board"
    assert chosen.cable == "DE-SoC [USB-1]", "cable"
    assert chosen.device == "@2: 5CSE(BA6|MA6)/.. (0x02D020DD)", "FPGA device"
    assert chosen.idcode == "02D020DD", "FPGA idcode"
    assert chosen.port is None, "a blaster II name has no bus-port"


def test_a_plain_blaster_is_not_the_de10_nano() -> None:
    """O IDCODE da FPGA num USB-Blaster comum não é um DE10-Nano."""
    text = "1) USB-Blaster [1-2]\n  02D020DD   5CSE(BA6|MA6)/..\n"
    env = host("one-chain")
    cables = parse_jtagconfig(text)
    env = type(env)(
        env.boards, env.inventory, cables, env.resolve_port, env.lock_free
    )
    assert [r.candidates for r in env.reports()] == [()], "no candidate"


def test_the_de10_nano_doctor_suggests_the_hps_setup() -> None:
    """O erro 209025 é evitado por um conselho, sem mudar nada."""
    checks = run_doctor(host("de10-nano"), [], [])
    assert _levels(checks)["HPS in the chain of DE-SoC [USB-1]"] == WARN, "hps"


def test_the_doctor_tells_when_the_blaster_ii_firmware_is_not_loaded() -> None:
    """09fb:6010 indica que o jtagd ainda não carregou o firmware."""
    usb = parse_lsusb(BLASTER_II_COLD)
    checks = run_doctor(host("empty"), usb, [])
    assert _levels(checks)["USB-Blaster II"] == WARN, "cold"
    warm = run_doctor(host("empty"), parse_lsusb(BLASTER_II_WARM), [])
    assert _levels(warm)["DE10-Nano cable"] == WARN, "warm without a cable"
    present = run_doctor(host("de10-nano"), parse_lsusb(BLASTER_II_WARM), [])
    assert ("DE10-Nano cable" in _levels(present)) is False, "cable seen"


def test_the_vidor_only_gets_instructions() -> None:
    """O MKR Vidor no USB sem cabo recebe instruções."""
    checks = run_doctor(host("empty"), parse_lsusb(VIDOR), [])
    vidor = next(c for c in checks if c.name == "MKR Vidor 4000")
    assert vidor.level == WARN, "level"
    assert ("USBBlaster sketch" in vidor.hint) is True, "tells the sketch"
    assert ("do not write it" in vidor.hint) is True, "does not write it"


def test_the_vidor_with_the_sketch_is_a_usb_blaster() -> None:
    """Com o sketch, o blaster emulado é encontrado."""
    text = "1) USB-Blaster [1-4]\n  020F20DD   10CL016\n"
    base = host("empty")
    env = type(base)(
        base.boards,
        base.inventory,
        parse_jtagconfig(text),
        base.resolve_port,
        base.lock_free,
    )
    assert (
        select_board(env, Request(board="mkr-vidor-4000")).board
        == "mkr-vidor-4000"
    ), "found"
    checks = run_doctor(env, parse_lsusb(VIDOR), [])
    assert ("MKR Vidor 4000" in _levels(checks)) is False, (
        "no instruction needed"
    )


def test_the_doctor_on_the_workstation_fixtures() -> None:
    """Quatro cabos sãos não falham, e a fixture do lsusb é lida."""
    usb = parse_lsusb((FIXTURES / "lsusb-workstation.txt").read_text())
    assert len(usb) == 9, "usb devices"
    checks = run_doctor(host("four-cables"), usb, [])
    assert any(c.level == FAIL for c in checks) is False, "no failure"
    assert _levels(checks)["jtagconfig"] == OK, "jtagconfig"
    assert ("MKR Vidor 4000" in _levels(checks)) is True, (
        "the Vidor is on the workstation"
    )


def test_the_doctor_flags_a_broken_chain_and_stray_processes() -> None:
    """Cadeia quebrada falha com dica e processo solto só avisa."""
    checks = run_doctor(host("broken"), [], [(4242, "quartus_pgm -c x")])
    levels = _levels(checks)
    assert levels["chain of USB-Blaster [1-2]"] == FAIL, "broken"
    assert levels["process 4242"] == WARN, "process"
    none = run_doctor(host("empty"), [], [])
    assert _levels(none)["cables"] == FAIL, "no cable"


def test_the_doctor_says_when_no_board_package_was_found() -> None:
    """Sem catálogo, a falha cita o catálogo, não o caso 7."""
    env = replace(host("four-cables"), boards={})
    assert _levels(run_doctor(env, [], []))["board packages"] == FAIL, (
        "catalog"
    )


def test_the_vidor_on_the_usb_is_listed_without_a_chain() -> None:
    """O SAMD21 em modo CDC é a placa, sem cadeia para ler."""
    env = host("empty")
    found = usb_only(env.boards, parse_lsusb(VIDOR), env.reports())
    assert [(o.board, o.usb_id) for o in found] == [
        ("mkr-vidor-4000", "2341:8056")
    ], "vidor"


def test_a_board_a_cable_explains_is_not_listed_as_usb_only() -> None:
    """O blaster II já carregado e com cadeia não fica órfão."""
    env = host("de10-nano")
    found = usb_only(env.boards, parse_lsusb(BLASTER_II_WARM), env.reports())
    assert found == [], "explained"


def test_the_cold_blaster_ii_is_listed_for_both_soc_boards() -> None:
    """Antes do firmware, o id serve às duas placas DE-SoC."""
    env = host("empty")
    found = usb_only(env.boards, parse_lsusb(BLASTER_II_COLD), env.reports())
    assert [o.board for o in found] == ["de0-nano-soc", "de10-nano"], "boards"


def test_a_plain_usb_blaster_names_no_board() -> None:
    """09fb:6001 é todo USB-Blaster, por isso nunca marca uma placa."""
    env = host("empty")
    line = "Bus 001 Device 003: ID 09fb:6001 Altera Blaster\n"
    assert usb_only(env.boards, parse_lsusb(line), env.reports()) == [], (
        "plain"
    )


def test_the_de0_nano_soc_is_told_from_the_de10_nano_by_the_fpga_idcode() -> (
    None
):
    """Mesmo cabo e HPS, IDCODE de FPGA diferente."""
    chosen = select_board(host("de0-nano-soc"), Request(platform_board="auto"))
    assert chosen.board == "de0-nano-soc", "board"
    assert chosen.idcode == "02D010DD", "idcode"
    assert chosen.device == "@2: 5CSE(BA4|MA4)/.. (0x02D010DD)", "device"


def test_the_vidor_pins_have_no_duplicate_ball() -> None:
    """O esquemático resolveu as sete bolas do .qsf oficial."""
    raw = yaml.safe_load((BOARDS / "mkr-vidor-4000" / "pins.yaml").read_text())
    balls = [s["pin"] for s in raw["signals"]]
    assert len(balls) == len(set(balls)), "unique balls"
    assert raw["conflicts"] == [], "conflicts"
    by_ball = {s["pin"]: s["name"] for s in raw["signals"]}
    assert by_ball["L4"] == "bHDMI_SDA", "L4"
    assert by_ball["R7"] == "oFLASH_HOLD", "R7"
    assert by_ball["T7"] == "oFLASH_WP", "T7"


def test_the_vidor_chain_idcode_is_the_one_of_the_quartus_database() -> None:
    """020F20DD é o 10CL016 (e o EP3C16), não o 020F10DD."""
    board = host("empty").boards["mkr-vidor-4000"]
    assert board.jtag.chain[0].idcode == "020F20DD", "idcode"
