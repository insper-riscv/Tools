"""The display without a window, and a board with one scalar LED."""

import shutil
from pathlib import Path

from multifpga_support import BOARDS, CHIPS, platform_file
from support import check_in, check_not_in

from riscv_tools.board_generate import Generated, GenerateRequest, generate


def _top(tmp_path: Path, old: str, new: str) -> str:
    """Generate the DE0-CV top with one platform text replaced."""
    text = platform_file("de0-cv").read_text(encoding="utf-8")
    check_in(old, text)
    target = tmp_path / "platform.yaml"
    target.write_text(text.replace(old, new), encoding="utf-8")
    result: Generated = generate(
        GenerateRequest(target, None, BOARDS, CHIPS, (), True)
    )
    name = next(n for n in result.files if n.endswith("_top.vhd"))
    return " ".join(result.files[name].split())


def test_a_display_without_a_window_is_left_off(tmp_path: Path) -> None:
    """Without `DISPLAY` in `peripherals` the SoC rejects the index."""
    block = "  DISPLAY:\n    base: 0xD0000000\n    size: 16\n"
    top = _top(tmp_path, block, "")
    check_in("soc_display => false", top)
    check_not_in("display_hex", top)
    check_not_in("display_vjtag", top)
    check_in("HEX0 <= (others => '1');", top)
    check_in("LEDR <= (others => '0');", top)


def test_a_single_led_is_not_an_aggregate(tmp_path: Path) -> None:
    """A scalar port takes a scalar value."""
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS, boards)
    board = boards / "de0-cv" / "board.yaml"
    text = board.read_text(encoding="utf-8")
    check_in('"LEDR[9:0]"', text)
    board.write_text(
        text.replace('"LEDR[9:0]"', '"LEDR[0]"'), encoding="utf-8"
    )
    text = platform_file("de0-cv").read_text(encoding="utf-8")
    platform = tmp_path / "platform.yaml"
    one = text.replace("  leds:\n    count: 10\n", "  leds:\n    count: 1\n")
    platform.write_text(one, encoding="utf-8")
    result = generate(GenerateRequest(platform, None, boards, CHIPS, (), True))
    name = next(n for n in result.files if n.endswith("_top.vhd"))
    check_not_in("LEDR_0 <= (", result.files[name])
    check_in("\tLEDR_0 <= display_fail;", result.files[name])
