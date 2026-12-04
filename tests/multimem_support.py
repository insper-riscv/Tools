"""O que os testes das memórias de uma plataforma de placa dividem."""

from pathlib import Path
from typing import Any

from multifpga_support import BOARDS, CHIPS

from riscv_tools.board_generate import Generated, GenerateRequest, generate


def without_flash(platform: dict[str, Any]) -> None:
    """Tira da plataforma os bancos e o controlador de FLASH."""
    platform.pop("flash", None)
    platform.setdefault("peripherals", {}).pop("FLASH_CTRL", None)
    interrupts: dict[str, Any] = platform.get("interrupts") or {}
    sources: list[dict[str, Any]] = interrupts.get("sources") or []
    if sources:
        interrupts["sources"] = [s for s in sources if s["name"] != "FLASH"]


def generated(path: Path) -> Generated:
    """Gera o projeto da plataforma."""
    return generate(
        GenerateRequest(path, None, BOARDS, CHIPS, accept_inferred=True)
    )


def top_of(result: Generated) -> str:
    """Dá o topo com os brancos juntados."""
    top = next(t for n, t in result.files.items() if n.endswith("_top.vhd"))
    return " ".join(top.split())
