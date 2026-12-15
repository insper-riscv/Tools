"""Apoio aos testes de várias memórias num lado da plataforma."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from multifpga_support import BOARDS, CHIPS, platform_file
from support import check_in

from riscv_tools import board_check
from riscv_tools.board_generate import Generated, GenerateRequest, generate
from riscv_tools.board_schema import Catalog
from riscv_tools.board_schema.platform_fields import read_platform_file
from riscv_tools.memory_map import load_platform, validate_platform


def board_changes(end: int) -> dict[str, Any]:
    """Dá as palavras do hospedeiro no fim da RAM e os relógios.

    Parameters
    ----------
    end : int
        O primeiro byte depois da RAM.

    Returns
    -------
    dict of {str: Any}
        `reserved` e `clocks`, com o relógio de memória.
    """
    return {
        "reserved": {
            "tohost": {"base": end - 0x18, "size": 8},
            "fromhost": {"base": end - 0x10, "size": 8},
        },
        "clocks": {
            "core": {"mhz": 50, "phase_ps": 8250},
            "fetch": {"mhz": 50, "phase_ps": 0},
            "mem": {"mhz": 100},
        },
    }


def without_flash(platform: dict[str, Any]) -> None:
    """Tira da plataforma os bancos e o controlador de FLASH.

    Parameters
    ----------
    platform : dict of {str: Any}
        A plataforma lida do arquivo, mudada no lugar.
    """
    platform.pop("instr_banks", None)
    platform.setdefault("peripherals", {}).pop("FLASH_CTRL", None)
    interrupts: dict[str, Any] = platform.get("interrupts") or {}
    sources: list[dict[str, Any]] = interrupts.get("sources") or []
    if sources:
        interrupts["sources"] = [s for s in sources if s["name"] != "INSTR"]


def write_platform(
    tmp_path: Path,
    memory: dict[str, list[dict[str, Any]]],
    board: str,
    changes: dict[str, Any],
) -> Path:
    """Grava uma plataforma de placa com as memórias dadas.

    Parameters
    ----------
    tmp_path : Path
        A pasta.
    memory : dict of {str: list}
        `instructions` e `data`.
    board : str
        A placa da fixture.
    changes : dict of {str: Any}
        As seções de topo que o teste troca.

    Returns
    -------
    Path
        O `platform.yaml`, sem a FLASH atualizável.
    """
    platform = yaml.safe_load(platform_file(board).read_text("utf-8"))
    platform["memory"] |= memory
    without_flash(platform)
    platform.update(changes)
    path = tmp_path / "platform.yaml"
    path.write_text(yaml.safe_dump(platform, sort_keys=False), "utf-8")
    return path


def generate_project(path: Path) -> Generated:
    """Gera o projeto da plataforma.

    Parameters
    ----------
    path : Path
        O `platform.yaml`.

    Returns
    -------
    Generated
        Os arquivos e os avisos.
    """
    return generate(
        GenerateRequest(path, None, BOARDS, CHIPS, accept_inferred=True)
    )


def top_of(result: Generated) -> str:
    """Dá o topo com os brancos juntados.

    Parameters
    ----------
    result : Generated
        O projeto.

    Returns
    -------
    str
        O texto do topo.
    """
    top = next(t for n, t in result.files.items() if n.endswith("_top.vhd"))
    return " ".join(top.split())


def map_problems(path: Path) -> str:
    """Junta os problemas do mapa.

    Parameters
    ----------
    path : Path
        O `platform.yaml`.

    Returns
    -------
    str
        Os problemas, separados por barras.
    """
    return " | ".join(str(p) for p in validate_platform(load_platform(path)))


def check_refused(path: Path, message: str) -> None:
    """Confere que o carregador recusa a plataforma.

    Parameters
    ----------
    path : Path
        O `platform.yaml`.
    message : str
        A expressão que a recusa casa.
    """
    with pytest.raises(ValueError, match=message):
        load_platform(path)


def check_board_finds(path: Path, tmp_path: Path, text: str) -> None:
    """Confere que a conferência contra a placa acha um problema.

    Parameters
    ----------
    path : Path
        O `platform.yaml`.
    tmp_path : Path
        A raiz do projeto.
    text : str
        O trecho esperado.
    """
    found = board_check.check_platform(
        read_platform_file(path),
        tmp_path,
        catalog=Catalog(BOARDS, CHIPS),
        accept_inferred_pins=True,
    )
    check_in(text, " ".join(str(f) for f in found))
