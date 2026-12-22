"""Testes dos bancos A e B opcionais (`app_api.bank_choice`)."""

from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import workspace_of
from support import check, check_equal, check_false, check_in, check_not_in

from riscv_tools import memory_map
from riscv_tools.app_api import edit
from riscv_tools.app_api.bank_choice import follow_boot_memory
from riscv_tools.app_api.envelope import ApiError
from riscv_tools.app_api.problems import Checked
from riscv_tools.app_api.yaml_doc import Change
from riscv_tools.board_generate.core import Generated, GenerateRequest
from riscv_tools.memory_choice.banks import bank_step
from riscv_tools.memory_map.config_view import config_from_platform
from riscv_tools.new_project import ProjectSpec, create_platform
from riscv_tools.new_project import build as build_module

OFF = Change("delete", ("instr_banks", "banks"))
ON = Change("set", ("instr_banks", "banks"), "auto")
INSTR_SIZE = ("memory", "instructions", 0, "size")


def _map_only(platform: Path, root: Path) -> Checked:
    """Confere de verdade só o mapa, sem o topo da placa."""
    try:
        memory_map.render_all(platform, root)
    except ValueError as error:
        raise ApiError("check_failed", str(error)) from error
    return Checked(())


@pytest.fixture(autouse=True)
def fake_boards(monkeypatch: pytest.MonkeyPatch) -> None:
    """Troca o topo da placa e deixa o mapa ser conferido."""

    def render(request: GenerateRequest) -> Generated:
        check(request.platform_file.is_file())
        return Generated("n", "f", {"top.vhd": ""}, [], None)

    monkeypatch.setattr(build_module, "generate", render)
    monkeypatch.setattr(edit, "check_platform", _map_only)


def _created(
    tmp_path: Path, *, software: bool = True, target: str = "fpga"
) -> tuple[Path, str]:
    """Cria um projeto e dá a raiz e o caminho da plataforma."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(
        name="demo",
        board="de0-cv" if target == "fpga" else "",
        target=target,
        software=software,
        profile="rv32im",
    )
    folder = create_platform(root, spec).folder
    return root, (folder / "platform.yaml").as_posix()


def _apply(root: Path, file: str, *changes: Change) -> dict[str, Any]:
    """Roda o `apply` e devolve os dados da resposta."""
    return edit.apply(root, file, edit.ApplyRequest(changes)).data


def _files(root: Path, file: str) -> tuple[dict[str, Any], ...]:
    """Lê a plataforma e o config, e confere e grava o mapa."""
    platform = root / file
    memory_map.write_all(platform, root)
    _, mismatches = memory_map.check_memory_map(platform, root)
    check_equal([str(item) for item in mismatches], [])
    data = yaml.safe_load(platform.read_text())
    config = yaml.safe_load(platform.with_name("config.yaml").read_text())
    return cast("dict[str, Any]", data), cast("dict[str, Any]", config)


def _boot_source(root: Path, file: str) -> str:
    """Lê o `boot_memory.S` do projeto."""
    return (root / file).parent.joinpath("runtime/boot_memory.S").read_text()


def test_turning_the_banks_off_uses_the_whole_memory(tmp_path: Path) -> None:
    """Sem bancos, o programa e o boot usam a base de instruções."""
    root, file = _created(tmp_path)
    memory_map.write_all(root / file, root)
    leftover = (root / file).parent / "runtime/instr_banks.h"
    check(leftover.is_file())
    done = _apply(root, file, OFF)
    data, config = _files(root, file)
    check_not_in("instr_banks", data)
    check_not_in("bank_specs", data["generate"])
    check_not_in("banks_h", data["generate"])
    check_equal(
        data["boot"]["entry"], data["memory"]["instructions"][0]["base"]
    )
    check_not_in("flash_image", config)
    check_equal(
        config["toolchain"]["specs"], data["generate"]["specs"]["path"]
    )
    check_not_in("instr_banks.h", _boot_source(root, file))
    check_not_in("instr_banks", config_from_platform(root / file))
    check_in(["generate", "bank_specs"], done["derived"])
    check_equal(len([f for f in done["files"] if f.endswith(".S")]), 1)
    # O cabeçalho que sobrou não é apagado nem conferido.
    check(leftover.is_file())


def test_turning_the_banks_on_again_restores_the_project(
    tmp_path: Path,
) -> None:
    """Desligar e ligar volta aos três arquivos de antes."""
    root, file = _created(tmp_path)
    before = (*_files(root, file), _boot_source(root, file))
    _apply(root, file, OFF)
    _apply(root, file, ON)
    check_equal((*_files(root, file), _boot_source(root, file)), before)
    check_in("region: INSTR", (root / file).read_text())


def test_deleting_the_whole_section_also_turns_off(tmp_path: Path) -> None:
    """Apagar `instr_banks` vale como apagar `instr_banks.banks`."""
    root, file = _created(tmp_path)
    _apply(root, file, Change("delete", ("instr_banks",)))
    data, config = _files(root, file)
    check_not_in("instr_banks", data)
    check_not_in("flash_image", config)
    _apply(root, file, ON)
    data, config = _files(root, file)
    check_equal(data["instr_banks"]["region"], "INSTR")
    check_equal(config["flash_image"], {"bank": "A", "version": 1})


def test_a_new_instr_size_does_not_bring_the_banks_back(
    tmp_path: Path,
) -> None:
    """Sem bancos, o tamanho só move o ponto de entrada."""
    root, file = _created(tmp_path)
    _apply(root, file, OFF)
    done = _apply(root, file, Change("set", INSTR_SIZE, "64K"))
    data, _ = _files(root, file)
    check_not_in("instr_banks", data)
    check_not_in(["instr_banks", "banks"], done["derived"])
    check_equal(data["boot"]["entry"], 0x00001000)
    _apply(root, file, ON)
    data, _ = _files(root, file)
    check_equal(
        [bank["size"] for bank in data["instr_banks"]["banks"]], ["32K", "32K"]
    )


def test_the_banks_follow_the_size_of_the_same_request(
    tmp_path: Path,
) -> None:
    """`auto` divide a memória como ela fica depois das mudanças."""
    root, file = _created(tmp_path)
    _apply(root, file, OFF)
    _apply(root, file, ON, Change("set", INSTR_SIZE, "64K"))
    data, _ = _files(root, file)
    check_equal(data["instr_banks"]["banks"][1]["base"], 0x00009000)


def test_a_project_without_programs_only_has_the_section(
    tmp_path: Path,
) -> None:
    """Sem `generate.specs`, não há arquivos de banco a escrever."""
    root, file = _created(tmp_path, software=False)
    _apply(root, file, OFF)
    _apply(root, file, ON)
    data = yaml.safe_load((root / file).read_text())
    check_equal(len(data["instr_banks"]["banks"]), 2)
    check_not_in("bank_specs", data["generate"])
    check_false((root / file).with_name("config.yaml").exists())


def test_a_platform_without_a_board_has_no_banks(tmp_path: Path) -> None:
    """A simulação recusa `auto`."""
    root, file = _created(tmp_path, target="simulation")
    with pytest.raises(ApiError, match="only a platform of a board"):
        _apply(root, file, ON)


def test_auto_needs_an_instruction_memory(tmp_path: Path) -> None:
    """Sem base e tamanho não há o que dividir."""
    root, file = _created(tmp_path)
    with pytest.raises(ApiError, match=r"needs memory\.instructions"):
        _apply(root, file, Change("delete", ("memory", "instructions")), ON)


def test_a_boot_source_that_has_the_header_is_kept() -> None:
    """Ligar não inclui o cabeçalho duas vezes."""
    text = '#include "instr_banks.h"\n#include "boot_config.h"\n'
    check_equal(follow_boot_memory(text, True), text)


def test_only_an_erased_memory_needs_whole_sectors() -> None:
    """NOR e `sector_bytes` pedem setores; as demais, 1 KiB."""
    check_equal(bank_step({"type": "onchip"}), 1024)
    check_equal(bank_step({"type": "emulated"}), 1024)
    check_equal(bank_step({"type": "emulated", "sector_bytes": 4096}), 4096)
    check_equal(bank_step({"type": "flash"}), 4096)
    check_equal(bank_step({}), 4096)
