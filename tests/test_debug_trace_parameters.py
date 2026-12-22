"""Depuração, trace e parâmetros sobre uma mesma plataforma.

Os `DBG_*` ainda não têm hardware: a plataforma os descreve e os
comandos do computador os leem, mas o `config_pkg` e o `--set` os
recusam.
"""

import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml
from debug_support import write_debug_platform
from support import check_equal, check_in, write_de0cv, write_full_matrix
from trace_support import BASE, words, write_elf

from riscv_tools.config_package.config_pkg import render_variant
from riscv_tools.memory_map.core import load_platform
from riscv_tools.process import NO_LIMIT, run_tool

_DEBUG = {
    "DBG_MODULE": True,
    "DBG_JTAG": "PINS",
    "DBG_TRACE": True,
    "DBG_TRACE_SINK": "PIB",
}


def _platform(folder: Path, parameters: Mapping[str, object]) -> Path:
    """Escreve a plataforma de depuração com `core.parameters`."""
    path = write_debug_platform(folder, "M, Zca, Zicsr", "28K")
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    data["core"]["parameters"] = dict(parameters)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def _cli(folder: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Roda o `riscv-tools` sobre a pasta."""
    module = [sys.executable, "-m", "riscv_tools.cli", "--root", str(folder)]
    return run_tool(
        [*module, *args],
        capture_output=True,
        text=True,
        check=False,
        timeout=NO_LIMIT,
        cwd=folder,
    )


def _program(folder: Path) -> None:
    """Um laço de três voltas seguido de um `ebreak`."""
    write_elf(folder / "program.elf", words(0x450D, 0x157D, 0xFD7D, 0x9002))


def test_the_debug_session_accepts_the_parameters(tmp_path: Path) -> None:
    """`debug` lê a plataforma que descreve depuração e trace."""
    _platform(tmp_path, _DEBUG)
    _program(tmp_path)
    done = _cli(
        tmp_path,
        "debug",
        "program.elf",
        "--platform",
        "platform.yaml",
        "--files-only",
    )
    check_equal(done.returncode, 0, done.stderr)


def test_the_decoder_accepts_the_parameters(tmp_path: Path) -> None:
    """`trace decode` lê as mesmas chaves, sem gerar o `config_pkg`."""
    _platform(tmp_path, _DEBUG)
    _program(tmp_path)
    # Sincronização no começo do programa, sem mais nada.
    start = 3 | (1 << 4) | (3 << 5) | ((BASE >> 1) << 7)
    payload = start.to_bytes(5, "little")
    (tmp_path / "trace.bin").write_bytes(bytes([len(payload)]) + payload)
    done = _cli(
        tmp_path,
        "trace",
        "decode",
        "--platform",
        "platform.yaml",
        "--elf",
        "program.elf",
        "--input",
        "trace.bin",
    )
    check_equal(done.returncode, 0, done.stderr)
    check_in(f"{BASE:#x}", done.stdout)


@pytest.mark.parametrize(
    ("written", "overrides"),
    [({"DBG_TRACE": True}, None), ({}, {"DBG_TRACE": True})],
)
def test_the_package_still_refuses_them(
    tmp_path: Path,
    written: dict[str, object],
    overrides: dict[str, bool | int | str] | None,
) -> None:
    """Nem a plataforma nem o `--set` ligam o que não há."""
    path = write_de0cv(tmp_path, {"parameters": written})
    write_full_matrix(tmp_path / "Core/profiles/matrix.yaml")
    with pytest.raises(ValueError, match="DBG_TRACE"):
        render_variant(load_platform(path), path, tmp_path, overrides)
