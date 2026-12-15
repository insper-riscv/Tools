"""Testes do `project migrate` e das pendências no `platform apply`."""

import json
import sys
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from migrate_support import (
    FOLDER,
    PLATFORM,
    base_of,
    project_of,
    snapshot,
)
from new_project_support import write
from support import check, check_equal, check_false, check_in, check_not_in

from riscv_tools import cli
from riscv_tools.app_api import edit
from riscv_tools.app_api.envelope import ApiError, Problem, Reply
from riscv_tools.app_api.problems import Checked
from riscv_tools.app_api.yaml_doc import Change
from riscv_tools.board_generate import ProjectRequest, build
from riscv_tools.board_inputs import InputError
from riscv_tools.memory_map import load_platform
from riscv_tools.migrate import build as migrate_build
from riscv_tools.migrate import origin, pending
from riscv_tools.migrate.command import MigrateRequest, migrate
from riscv_tools.migrate.programs import carry_programs, program_folders


def _passes(platform: Path, root: Path) -> Checked:
    """Passa sem achados."""
    check(platform.is_file() and root.is_dir())
    return Checked(())


def _no_map(platform: Path, root: Path) -> list[Path]:
    """Não gera o mapa de memória."""
    check(platform.is_file() and root.is_dir())
    return []


@pytest.fixture(autouse=True)
def quiet(monkeypatch: pytest.MonkeyPatch) -> None:
    """Troca a conferência e o mapa, que pedem a base real."""
    monkeypatch.setattr(migrate_build, "check_platform", _passes)
    monkeypatch.setattr(migrate_build, "write_all", _no_map)
    monkeypatch.setattr(edit, "check_platform", _passes)


def _request(
    tmp_path: Path, board: str, platform: str = PLATFORM, **options: Any
) -> MigrateRequest:
    """Monta a base, o projeto de origem e o pedido."""
    base = base_of(tmp_path / "base")
    source = project_of(tmp_path / "old", platform)
    return MigrateRequest(source, board, tmp_path / "new", base, **options)


def _items(reply: Reply) -> dict[str, dict[str, Any]]:
    """Indexa as pendências de uma resposta pelo nome."""
    listed = cast("list[dict[str, Any]]", reply.data["pending"])
    return {str(item["id"]): item for item in listed}


def _document(reply: Reply) -> dict[str, Any]:
    """Lê a plataforma nova."""
    path = Path(reply.data["workspace"]) / str(reply.data["platform"])
    return cast("dict[str, Any]", yaml.safe_load(path.read_text()))


def test_the_original_is_never_written(tmp_path: Path) -> None:
    """Cria o projeto novo e deixa o original byte a byte igual."""
    request = _request(tmp_path, "de0-cv")
    before = snapshot(request.source)
    reply = migrate(request)
    check_equal(snapshot(request.source), before)
    check_equal(reply.data["board"], "de0-cv")
    check_equal(reply.data["platform"], "src/cyclone-v/x/platform.yaml")
    check_false(reply.data["generated"])


def test_a_chip_the_board_lacks_is_pending(tmp_path: Path) -> None:
    """A FLASH NOR vira uma pendência de tipo, com as escolhas."""
    reply = migrate(_request(tmp_path, "de0-cv"))
    item = _items(reply)["memory_type:memory.instructions.0.type"]
    check(item["blocking"])
    check_in("flash", item["message"])
    check_in("sdram", [option["id"] for option in item["options"]])
    code = _document(reply)["memory"]["instructions"][0]
    check_equal((code["type"], code["size"]), ("emulated", "124K"))
    sdram = next(o for o in item["options"] if o["id"] == "sdram")
    paths = [change["path"] for change in sdram["changes"]]
    check_in(["memory", "data", 0, "offset"], paths)


def test_a_smaller_memory_is_pending_and_never_silent(tmp_path: Path) -> None:
    """A SDRAM menor reduz os dados com uma pendência."""
    reply = migrate(_request(tmp_path, "de0-nano"))
    item = _items(reply)["memory_size:memory.data.0.size"]
    check(item["blocking"])
    check_in("128M", item["message"])
    document = _document(reply)
    check_equal(document["memory"]["data"][0]["size"], "32M")
    # As palavras do hospedeiro acompanham o topo da RAM.
    check_equal(document["reserved"]["tohost"]["base"], 0x41FFFFE8)


def test_peripherals_follow_what_the_board_has(tmp_path: Path) -> None:
    """Vão os que a placa tem; os outros viram pendência."""
    reply = migrate(_request(tmp_path, "de0-cv"))
    items = _items(reply)
    peripherals = _document(reply)["peripherals"]
    check_in("KBD", peripherals)
    check_in("LEDR", peripherals)
    check_not_in("I2C0", peripherals)
    check(items["peripheral_missing:peripherals.I2C0"]["blocking"])
    check(items["peripheral_width:peripherals.LEDR.width"])


def test_what_the_board_cannot_do_is_pending(tmp_path: Path) -> None:
    """O console em pinos e o modo de vídeo viram pendências."""
    reply = migrate(_request(tmp_path, "de0-cv"))
    items = _items(reply)
    check(items["console:console"]["blocking"])
    check(items["video_mode:io.video.width"]["blocking"])
    document = _document(reply)
    check_equal(document["console"], "jtag")
    check_equal(document["io"]["video"], {})


def test_chosen_pins_are_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Os pinos escolhidos na placa antiga não vão."""
    text = PLATFORM.replace(
        "device: keyboard}", "device: keyboard, pins: {clk: GPIO_0}}"
    )

    def without_pins(path: Path) -> dict[str, Any]:
        """Carrega a plataforma como um Tools que aceita `pins`."""
        plain = path.with_name("plain.yaml")
        plain.write_text(path.read_text().replace(", pins: {clk: GPIO_0}", ""))
        loaded = load_platform(plain)
        plain.unlink()
        return loaded

    monkeypatch.setattr(origin, "load_platform", without_pins)
    reply = migrate(_request(tmp_path, "de0-cv", text))
    item = _items(reply)["peripheral_pins:peripherals.KBD.pins"]
    check(item["blocking"])
    check_not_in("pins", _document(reply)["peripherals"]["KBD"])


def test_the_code_and_the_files_go_along(tmp_path: Path) -> None:
    """Vão as aplicações e os arquivos da pessoa, sem o que se gera."""
    reply = migrate(_request(tmp_path, "de0-cv"))
    target = Path(reply.data["project"])
    check((target / "software/c/src/main.c").is_file())
    check((target / "NOTAS.txt").is_file())
    check_false((target / "software/c/build").exists())
    folder = target / "hardware/src/cyclone-v/x"
    check((folder / "extra.c").is_file())
    check_false((folder / "config_pkg.vhd").exists())
    toml = (target / "software/c/rv32.toml").read_text()
    check_in("../../hardware/src/cyclone-v/x/config.yaml", toml)
    config = yaml.safe_load((folder / "config.yaml").read_text())
    check_in("src/cyclone-v/x/extra.c", config["paths"]["sources"])
    check_in("Platform/runtime/jtag/stdio.c", config["paths"]["sources"])
    check_equal(reply.data["carried"]["software"], ["software/c"])
    manifest = yaml.safe_load((target / "project.yaml").read_text())
    check_equal(manifest["board"], "de0-cv")


def test_a_dry_run_leaves_nothing(tmp_path: Path) -> None:
    """O relatório é o mesmo e nenhuma pasta fica."""
    request = _request(tmp_path, "de0-cv", dry_run=True)
    reply = migrate(request)
    check_false(request.target.exists())
    check_false(reply.data["created"])
    check_in("console:console", _items(reply))


@pytest.mark.parametrize(
    ("board", "target", "code"),
    [
        ("de2-115", "new", "invalid_request"),
        ("nope", "new", "unknown_board"),
        ("de0-cv", "old/inside", "invalid_request"),
        ("de0-cv", "base", "exists"),
    ],
)
def test_a_bad_request_is_refused(
    tmp_path: Path, board: str, target: str, code: str
) -> None:
    """Recusa a mesma placa, uma desconhecida e uma pasta ruim."""
    request = _request(tmp_path, board)
    request = MigrateRequest(
        request.source, board, tmp_path / target, request.base
    )
    with pytest.raises(ApiError) as raised:
        migrate(request)
    check_equal(raised.value.code, code)


def test_a_rule_error_gives_up_a_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O erro de blocos de RAM reduz a memória, com pendência."""

    def full(platform: Path, root: Path) -> Checked:
        check(root.is_dir())
        if "124K" not in platform.read_text():
            return Checked(())
        return Checked((Problem("error", "E needs 126 blocks", "V11"),))

    monkeypatch.setattr(migrate_build, "check_platform", full)
    text = PLATFORM.replace("size: 1020K", "size: 124K")
    request = _request(tmp_path, "de0-nano", text)
    items = _items(migrate(request))
    check_in("memory_type:memory.instructions.0.type", items)


def test_an_error_without_a_rule_stays_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O que não se sabe ceder fica com a mensagem da regra."""

    def broken(platform: Path, root: Path) -> Checked:
        check(platform.is_file() and root.is_dir())
        return Checked((Problem("error", "E something", "V99"),))

    monkeypatch.setattr(migrate_build, "check_platform", broken)
    items = _items(migrate(_request(tmp_path, "de0-cv")))
    check(items["check:0"]["blocking"])
    check_in("V99", items["check:0"]["message"])


def _migrated(tmp_path: Path) -> tuple[Path, str, Reply]:
    """Migra e devolve a raiz, a plataforma e a resposta."""
    reply = migrate(_request(tmp_path, "de0-cv"))
    return Path(reply.data["workspace"]), str(reply.data["platform"]), reply


def test_apply_resolves_the_pending_items(tmp_path: Path) -> None:
    """Uma pendência sai quando o pedido a cita ou a escreve."""
    root, file, reply = _migrated(tmp_path)
    total = len(reply.data["pending"])
    shown = edit.show(root, file).data["migration"]
    check_equal(len(shown["pending"]), total)
    check_equal(shown["from"]["board"], "de2-115")
    checked = edit.check(root, file)
    check_false(checked.data["passed"])
    check_in("migration", [p.code for p in checked.problems])
    request = edit.ApplyRequest(
        (Change("set", ("memory", "instructions", 0, "type"), "emulated"),),
        resolve=("console:console",),
    )
    left = edit.apply(root, file, request).data["pending"]
    names = [item["id"] for item in left]
    check_not_in("console:console", names)
    check_not_in("memory_type:memory.instructions.0.type", names)
    check_equal(len(names), total - 2)
    rest = edit.ApplyRequest((), resolve=tuple(names))
    check_equal(edit.apply(root, file, rest).data["pending"], [])
    check(edit.check(root, file).data["passed"])


def test_a_dry_apply_keeps_the_pending_items(tmp_path: Path) -> None:
    """Com `dry_run` o arquivo não muda."""
    root, file, _ = _migrated(tmp_path)
    path = pending.file_of(root / file)
    before = path.read_text()
    request = edit.ApplyRequest((), resolve=("console:console",), dry_run=True)
    edit.apply(root, file, request)
    check_equal(path.read_text(), before)


def test_an_unknown_item_is_refused(tmp_path: Path) -> None:
    """Resolver o que não existe é um pedido inválido."""
    root, file, _ = _migrated(tmp_path)
    request = edit.ApplyRequest((), resolve=("nope",))
    with pytest.raises(ApiError) as raised:
        edit.apply(root, file, request)
    check_equal(raised.value.code, "invalid_request")


def test_the_generation_waits_for_the_pending_items(tmp_path: Path) -> None:
    """O `apply --generate` grava e não gera."""
    root, file, _ = _migrated(tmp_path)
    request = edit.ApplyRequest((), generate=True)
    reply = edit.apply(root, file, request)
    check(reply.data["applied"])
    check_in("migration", [p.code for p in reply.problems])


def test_the_board_project_is_refused_while_pending(tmp_path: Path) -> None:
    """O `board generate` recusa o hardware."""
    root, file, _ = _migrated(tmp_path)
    with pytest.raises(InputError, match="pending items"):
        build(ProjectRequest(root=root, platform=file, out="build"))


def test_a_broken_pending_file_blocks(tmp_path: Path) -> None:
    """Sem saber o que falta, não se gera."""
    root, file, _ = _migrated(tmp_path)
    pending.file_of(root / file).write_text("pending: 1\n")
    with pytest.raises(InputError, match="not a migration file"):
        build(ProjectRequest(root=root, platform=file, out="build"))
    with pytest.raises(ApiError):
        edit.check(root, file)


def test_the_command_answers_a_document(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`project migrate` responde no contrato JSON."""
    request = _request(tmp_path, "de0-cv")
    arguments = (
        f"project migrate --dir {request.source} --board de0-cv "
        f"--to {request.target} --base {request.base} --dry-run"
    )
    monkeypatch.setattr(sys, "argv", ["riscv-tools", *arguments.split()])
    with pytest.raises(SystemExit) as left:
        cli.main()
    check_equal(left.value.code, 0)
    found = json.loads(capsys.readouterr().out)
    check_equal(found["command"], "project.migrate")
    check(found["data"]["pending"])


def test_the_command_needs_a_board_and_a_folder(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sem `--board` e `--to` o pedido é inválido."""
    monkeypatch.setattr(sys, "argv", ["riscv-tools", "project", "migrate"])
    with pytest.raises(SystemExit) as left:
        cli.main()
    check_equal(left.value.code, 1)
    found = json.loads(capsys.readouterr().out)
    check_equal(found["error"]["code"], "invalid_request")


def test_the_programs_go_along(tmp_path: Path) -> None:
    """A pasta `tests/` e a que o `config.yaml` nomeia vão."""
    request = _request(tmp_path, "de0-cv")
    old = request.source / "hardware"
    files = {
        "tests/c/ola/src.c": "int main(void) { return 0; }\n",
        "tests/asm/soma/src.S": "nop\n",
        "meus/prog/src.c": "int main(void) { return 1; }\n",
        "notas/x.txt": "fora\n",
    }
    for name, text in files.items():
        write(old / name, text)
    config = old / FOLDER / "config.yaml"
    config.write_text(
        "paths:\n  c_dir: meus\n  asm_dir: ../fora\n  sources: []\n"
    )
    before = snapshot(request.source)
    reply = migrate(request)
    new = Path(reply.data["workspace"])
    for name in ("tests/c/ola/src.c", "tests/asm/soma/src.S"):
        check_equal((new / name).read_bytes(), (old / name).read_bytes())
    check((new / "meus/prog/src.c").is_file())
    check_false((new / "notas").exists())
    items = _items(reply)
    check_not_in("program_conflict", items)
    check_not_in("tests", items["workspace_files"]["message"].split())
    check_in("notas", items["workspace_files"]["message"])
    check_equal(snapshot(request.source), before)


def test_a_program_in_conflict_is_not_overwritten(tmp_path: Path) -> None:
    """O arquivo do projeto novo fica, e o do original ao lado."""
    old, new = tmp_path / "old", tmp_path / "new"
    write(old / "tests/c/ola/src.c", "meu\n")
    write(old / "tests/c/igual/src.c", "igual\n")
    write(new / "tests/c/ola/src.c", "novo\n")
    write(new / "tests/c/igual/src.c", "igual\n")
    folders = program_folders(old, old / "config.yaml")
    found = carry_programs(old, new, folders)
    check_equal([item.code for item in found], ["program_conflict"])
    check_in("tests/c/ola/src.c", found[0].message)
    check_not_in("igual", found[0].message)
    check_equal((new / "tests/c/ola/src.c").read_text(), "novo\n")
    beside = new / "tests/c/ola/src.c.original"
    check_equal(beside.read_text(), "meu\n")
    check_false((new / "tests/c/igual/src.c.original").exists())


@pytest.mark.parametrize("stem", ["rv32im-fpga", "rv-fpga"])
def test_the_specs_files_are_read_from_the_platform(
    tmp_path: Path, stem: str
) -> None:
    """Os `.specs` gerados saem pelo nome que o `platform.yaml` declara.

    O nome antigo (`rv32im-fpga`) e o neutro (`rv-fpga`) valem igual:
    nenhum dos dois é uma lista fixa do Tools.
    """
    runtime = f"{FOLDER}/runtime"
    platform = PLATFORM.replace(
        "generate:\n",
        "generate:\n"
        f"  specs: "
        f"{{path: {runtime}/{stem}.specs, instr: INSTR, data: DATA}}\n"
        f"  bank_specs:\n    - {{path: {runtime}/{stem}-bank-a.specs}}\n",
        1,
    )
    request = _request(tmp_path, "de0-cv", platform)
    old = request.source / "hardware" / FOLDER / "runtime"
    for name in (f"{stem}.specs", f"{stem}-bank-a.specs", "mine.specs"):
        (old / name).parent.mkdir(parents=True, exist_ok=True)
        (old / name).write_text("%rename link x\n")
    reply = migrate(request)
    target = Path(reply.data["project"])
    runtime_dir = target / "hardware/src/cyclone-v/x/runtime"
    check((runtime_dir / "mine.specs").is_file())
    check_false((runtime_dir / f"{stem}.specs").exists())
    check_false((runtime_dir / f"{stem}-bank-a.specs").exists())
