"""The options of the command line: no prefixes."""

import argparse
import sys

import pytest
from support import check_equal, check_in, check_is

from riscv_tools.cli import parser_board_group
from riscv_tools.cli.parser import main

GENERATE = ["board", "generate", "--platform", "p.yaml", "--out", "build"]


def _generate(
    monkeypatch: pytest.MonkeyPatch, *argv: str
) -> argparse.Namespace:
    """Parse a `board generate` line and give what the command got."""
    seen: list[argparse.Namespace] = []
    monkeypatch.setattr(parser_board_group, "cmd_board_generate", seen.append)
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *argv])
    main()
    return seen[0]


@pytest.mark.parametrize(
    "argv",
    [
        [*GENERATE, "--board", "de0-cv"],
        ["--board", "de0-cv", *GENERATE],
    ],
)
def test_board_generate_takes_the_board_on_either_side(
    monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> None:
    """`--board` names the board, never the catalog folder."""
    args = _generate(monkeypatch, *argv)
    check_equal(args.select_board, "de0-cv")
    check_is(args.boards_dir, None)


@pytest.mark.parametrize(
    "argv",
    [
        ["--conf", "c.yaml", *GENERATE],
        [*GENERATE, "--chips", "chips"],
        ["board", "scan", "--inv", "boards.yaml"],
        ["--config", "c.yaml", "sim", "--onl", "a"],
    ],
)
def test_an_option_prefix_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> None:
    """A shortened option is an error, not another option."""
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *argv])
    with pytest.raises(SystemExit) as caught:
        main()
    check_equal(caught.value.code, 2)
    check_in("error:", capsys.readouterr().err)
