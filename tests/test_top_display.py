"""O display sem janela e uma placa com um LED escalar."""

import shutil
from pathlib import Path

from multifpga_support import BOARDS, CHIPS, platform_file

from riscv_tools.board_generate import Generated, GenerateRequest, generate


def _top(tmp_path: Path, old: str, new: str) -> str:
    """Gera o topo da DE0-CV com um texto da plataforma trocado."""
    text = platform_file("de0-cv").read_text(encoding="utf-8")
    assert old in text
    target = tmp_path / "platform.yaml"
    target.write_text(text.replace(old, new), encoding="utf-8")
    result: Generated = generate(
        GenerateRequest(target, None, BOARDS, CHIPS, (), True)
    )
    name = next(n for n in result.files if n.endswith("_top.vhd"))
    return " ".join(result.files[name].split())


def test_a_display_without_a_window_is_left_off(tmp_path: Path) -> None:
    """Sem `DISPLAY` em `peripherals` o SoC recusa o índice."""
    block = "  DISPLAY:\n    base: 0xD0000000\n    size: 16\n"
    top = _top(tmp_path, block, "")
    assert "soc_display => false" in top
    assert "display_hex" not in top
    assert "display_vjtag" not in top
    assert "HEX0 <= (others => '1');" in top
    assert "LEDR <= (others => '0');" in top


def test_a_single_led_is_not_an_aggregate(tmp_path: Path) -> None:
    """Uma porta escalar recebe um valor escalar."""
    boards = tmp_path / "boards"
    shutil.copytree(BOARDS, boards)
    board = boards / "de0-cv" / "board.yaml"
    text = board.read_text(encoding="utf-8")
    assert '"LEDR[9:0]"' in text
    board.write_text(
        text.replace('"LEDR[9:0]"', '"LEDR[0]"'), encoding="utf-8"
    )
    text = platform_file("de0-cv").read_text(encoding="utf-8")
    platform = tmp_path / "platform.yaml"
    one = text.replace("  leds:\n    count: 10\n", "  leds:\n    count: 1\n")
    platform.write_text(one, encoding="utf-8")
    result = generate(GenerateRequest(platform, None, boards, CHIPS, (), True))
    name = next(n for n in result.files if n.endswith("_top.vhd"))
    assert "LEDR_0 <= (" not in result.files[name]
    assert "\tLEDR_0 <= display_fail;" in result.files[name]
