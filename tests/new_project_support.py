"""Dados comuns dos testes do `new-project`."""

from pathlib import Path
from typing import Any

import yaml
from catalog_support import SDRAM_CHIP
from support import profile_matrix

from riscv_tools.new_project.fetch import MODULES
from riscv_tools.process import QUICK, run_tool

# Chip de SDRAM de 64 MiB com o nome do da DE0-CV.
CHIP: dict[str, Any] = {**SDRAM_CHIP, "chip": "IS42S16320D-7"}


def vga() -> dict[str, Any]:
    """Monta o papel `video` de uma saída VGA de 4 bits por canal."""
    mode = "640x480@60"
    return {
        "kind": "vga",
        "channel_bits": 4,
        "signals": "VGA",
        "default_mode": mode,
        "modes": [mode],
    }


BOARDS = Path(__file__).parent / "fixtures" / "boards"
TARGET_FILE = Path(__file__).parent / "fixtures/platform_data/fpga.yaml"
SIMULATION_FILE = TARGET_FILE.with_name("simulation.yaml")
ASIC_FILE = TARGET_FILE.with_name("asic-generic.yaml")
# Memórias de um projeto novo em cada placa de teste.
DEFAULTS: dict[str, tuple[str, str, str]] = {
    "de0-cv": ("124K", "sdram", "64M"),
    "de0-nano": ("28K", "sdram", "32M"),
    "de2-115": ("124K", "sdram", "128M"),
    "mkr-vidor-4000": ("12K", "emulated", "8K"),
}


def write_platform_data(workspace: Path, board: str) -> None:
    """Escreve o alvo e os padrões de uma placa na `Platform`."""
    rom, kind, ram = DEFAULTS[board]
    target = workspace / "Platform/targets/fpga.yaml"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(TARGET_FILE.read_text())
    simulation = target.with_name("simulation.yaml")
    simulation.write_text(SIMULATION_FILE.read_text())
    target.with_name("asic-generic.yaml").write_text(ASIC_FILE.read_text())
    folder = workspace / "Platform/boards" / board
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "defaults.yaml").write_text(
        yaml.safe_dump(
            {
                "board": board,
                "memory": {
                    "instructions": {"type": "emulated", "size": rom},
                    "data": {"type": kind, "size": ram},
                },
            }
        )
    )


def write(path: Path, text: str) -> None:
    """Grava um arquivo, criando as pastas dele."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def workspace_of(root: Path) -> Path:
    """Grava um workspace pequeno: Platform, Memory e Core."""
    board = BOARDS / "de0-cv" / "board.yaml"
    write(root / "Platform/boards/de0-cv/board.yaml", board.read_text())
    write(root / "Platform/boards/families/cyclone-v.yaml", "")
    write(root / "Memory/chips/IS42S16320D-7.yaml", yaml.safe_dump(CHIP))
    matrix = yaml.safe_dump(profile_matrix("rv32i"))
    write(root / "Core/profiles/matrix.yaml", matrix)
    write(
        root / ".gitmodules",
        "".join(
            f'[submodule "{n}"]\n\tpath = {n}\n\turl = x\n'
            for n in ("Platform", "Memory")
        ),
    )
    write(
        root / "Platform/paths.yaml",
        "repository: Platform\nprovides:\n"
        "  soc:\n    requires: []\n    sources: [src/soc/soc.vhd]\n",
    )
    write(root / "Platform/src/soc/soc.vhd", "entity soc is end;\n")
    write(
        root / "Memory/paths.yaml",
        "repository: Memory\nprovides:\n"
        "  boot_memory:\n    requires: []\n"
        "    sources: [boot_memory.vhd]\n",
    )
    write(root / "Memory/boot_memory.vhd", "entity boot_memory is end;\n")
    write_platform_data(root, "de0-cv")
    return root


def git(folder: Path, *args: str) -> str:
    """Roda o `git` com identidade fixa e sem assinatura."""
    done = run_tool(
        [
            "git",
            "-C",
            str(folder),
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.com",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=QUICK,
    )
    return done.stdout.strip()


def repository(folder: Path, name: str) -> str:
    """Cria um repositório com um commit e devolve o hash dele."""
    write(folder / name, name)
    git(folder, "init", "--quiet", "--initial-branch=main")
    git(folder, "add", ".")
    git(folder, "commit", "--quiet", "-m", name)
    return git(folder, "rev-parse", "HEAD")


def platform_source(root: Path, url: str | None = None) -> dict[str, str]:
    """Cria uma Platform local que registra os quatro módulos."""
    shas = {name: repository(root / name, name) for name in MODULES}
    platform = root / "Platform"
    repository(platform, "paths.yaml")
    write(
        platform / ".gitmodules",
        "".join(
            f'[submodule "{n}"]\n\tpath = {n}\n\turl = {url or root / n}\n'
            for n in MODULES
        ),
    )
    for name, sha in shas.items():
        entry = f"160000,{sha},{name}"
        git(platform, "update-index", "--add", "--cacheinfo", entry)
    git(platform, "add", ".gitmodules")
    git(platform, "commit", "--quiet", "-m", "modules")
    return shas
