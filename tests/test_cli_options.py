"""Opções da linha de comando: sem prefixos e com a ajuda em dia."""

import argparse
import sys

import pytest
from support import check_equal, check_in, check_is, check_not_in

from riscv_tools.cli import parser_board_group
from riscv_tools.cli.parser import main

GENERATE = ["board", "generate", "--platform", "p.yaml", "--out", "build"]


def _generate(
    monkeypatch: pytest.MonkeyPatch, *argv: str
) -> argparse.Namespace:
    """Lê uma linha de `board generate` e dá o que o comando recebeu."""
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
    """`--board` nomeia a placa, nunca a pasta do catálogo."""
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
    """Uma opção abreviada é um erro, e não outra opção."""
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *argv])
    with pytest.raises(SystemExit) as caught:
        main()
    check_equal(caught.value.code, 2)
    check_in("error:", capsys.readouterr().err)


def _help_of(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    command: str,
) -> str:
    """Dá a ajuda de um subcomando numa linha larga."""
    monkeypatch.setenv("COLUMNS", "1000")
    monkeypatch.setattr(sys, "argv", ["riscv-tools", command, "--help"])
    with pytest.raises(SystemExit):
        main()
    return capsys.readouterr().out


def test_the_help_names_peripherals_that_the_command_accepts(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Nenhum nome da ajuda do `--peripherals` é um nome recusado."""
    out = _help_of(monkeypatch, capsys, "new-project")
    check_in("leds, switches, keys, display", out)
    check_not_in("ledr", out)


def test_the_help_of_manifest_names_the_real_default(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """O manifest fica em `real/` (mif) ou `sim/` (hex)."""
    out = _help_of(monkeypatch, capsys, "compile")
    check_in("<build_dir>/real/manifest.json", out)
    check_in("<build_dir>/sim/manifest.json", out)


def test_the_help_lists_the_commands_that_need_no_config(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A ajuda segue a lista que o parser confere."""
    monkeypatch.setenv("COLUMNS", "1000")
    monkeypatch.setattr(sys, "argv", ["riscv-tools", "--help"])
    with pytest.raises(SystemExit):
        main()
    out = capsys.readouterr().out
    check_in("calibrate, check-boards, check-boot-size", out)
    check_in("project, sources", out)
    check_not_in("`profile:`", out)
