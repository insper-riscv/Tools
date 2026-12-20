"""Testes da interface JSON do PlatformApp (`riscv_tools.app_api`)."""

import json
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import git, platform_source, workspace_of, write
from support import check, check_equal, check_false, check_in, check_not_in

from riscv_tools import cli, memory_map
from riscv_tools.app_api import base, edit, problems, project_files, spec_file
from riscv_tools.app_api.auto_base import (
    free_base,
    place_automatic,
    window_of,
)
from riscv_tools.app_api.envelope import ApiError, Problem
from riscv_tools.app_api.problems import Checked, problem
from riscv_tools.app_api.yaml_doc import (
    Change,
    apply_change,
    dump,
    load,
    read_change,
    to_json,
)

PLATFORM = """\
# Platform X (x), created by `riscv-tools new-project`.
platform: x
boards: [de0-cv]
top: Project/x_board
core:
  xlen: 32
  base: I
  extensions:
    - Zicsr   # CSRs
console: jtag
memory:
  boot:
    base: 0x00000000
    size: 4K
  instructions:
    - type: emulated
      base: 0x00001000
      size: 64K
      sector_bytes: 4096
  data:
    - type: sdram   # the SDRAM
      base: 0x40000000
      size: 64M
reserved:
  stdout: {base: 0x43FFFBE0, size: 1K+8}
  tohost: {base: 0x43FFFFE8, size: 8}
  fromhost: {base: 0x43FFFFF0, size: 8}
boot:
  entry: 0x00001000
instr_banks:
  region: INSTR
  banks:
    - {name: A, base: 0x00001000, size: 32K}
    - {name: B, base: 0x00009000, size: 32K}
clocks:
  core: {mhz: 50, phase_ps: 8250}
  mem: {mhz: 100}
io: {}
peripherals:
  UART:
    base: 0xC0000000
    size: 1K
"""
CONFIG = """\
# Configuração, created by `riscv-tools new-project`.
extends: ../../../Platform/config/data-sdram.yaml
paths:
  sources:
    - Platform/runtime/_exit.c
    - Platform/runtime/jtag/stdio.c
"""
FOLDER = "src/cyclone-v/x"
FILE = f"{FOLDER}/platform.yaml"


_BUS = {"on_bus": True}


def _project(tmp_path: Path) -> Path:
    """Monta um espaço de trabalho com uma plataforma criada."""
    root = workspace_of(tmp_path)
    folder = root / FOLDER
    folder.mkdir(parents=True)
    (folder / "platform.yaml").write_text(PLATFORM)
    (folder / "config.yaml").write_text(CONFIG)
    (root / "paths.yaml").write_text(
        "repository: Project\nprovides:\n"
        "  x_map:\n    requires: []\n    sources: [x.vhd]\n"
        "  x_board:\n    requires: [Platform/soc, x_map]\n"
        "    sources: []\n"
    )
    return root


def _set(path: str, value: Any) -> Change:
    """Escreve um `set` com o caminho separado por pontos."""
    keys = [int(k) if k.isdigit() else k for k in path.split(".")]
    return Change("set", tuple(keys), value)


def _no_errors(platform: Path, root: Path) -> Checked:
    """Passa sem achados, com um topo que usa a boot memory."""
    check(platform.is_file() and root.is_dir())
    return Checked((), {"top.vhd": "x : entity work.boot_memory;"})


@pytest.fixture
def passing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Troca a conferência da plataforma por uma que passa."""
    monkeypatch.setattr(edit, "check_platform", _no_errors)


def _apply(root: Path, *changes: Change, **options: Any) -> dict[str, Any]:
    """Roda o `apply` e devolve os dados da resposta."""
    request = edit.ApplyRequest(tuple(changes), **options)
    return edit.apply(root, FILE, request).data


def test_changes_keep_the_comments_and_the_hex() -> None:
    """O que não muda fica como estava escrito."""
    document = load(PLATFORM)
    apply_change(document, _set("memory.data.0.size", "32M"))
    apply_change(document, _set("peripherals.NEW.base", "0x80001000"))
    apply_change(document, Change("rename", ("peripherals", "UART"), to="U"))
    apply_change(document, Change("delete", ("io",)))
    apply_change(document, _set("core.extensions.1", "M"))
    text = dump(document)
    for kept in ("# the SDRAM", "# CSRs", "base: 0x80001000", "size: 32M"):
        check_in(kept, text)
    check_equal(list(yaml.safe_load(text)["peripherals"]), ["U", "NEW"])
    check_not_in("io:", text)
    check_equal(to_json(load(text))["boot"]["entry"], "0x00001000")


@pytest.mark.parametrize(
    "raw",
    [
        1,
        {"op": "move", "path": ["a"]},
        {"op": "set", "path": ["a"]},
        {"op": "rename", "path": ["a"]},
        {"op": "delete", "path": []},
        {"op": "delete", "path": [1.5]},
    ],
)
def test_a_malformed_change_is_refused(raw: object) -> None:
    """Operação, caminho e campos precisam estar completos."""
    with pytest.raises(ApiError, match="bad change"):
        read_change(raw)


def test_a_path_that_leads_nowhere_is_refused() -> None:
    """Apagar ou renomear o que não existe é um erro."""
    for change in (
        Change("delete", ("nada", "x")),
        Change("rename", ("peripherals", "X"), to="Y"),
        Change("rename", ("peripherals", "UART"), to="UART"),
    ):
        with pytest.raises(ApiError):
            apply_change(load(PLATFORM), change)


def test_an_automatic_address_avoids_the_taken_windows() -> None:
    """A janela é potência de dois, livre e alinhada."""
    check_equal(window_of({"size": 40}), 64)
    check_equal(window_of({}), 256)
    taken = {"A": {"base": "0x80000100", "size": 256}, "B": {"base": "auto"}}
    check_equal(free_base(taken, {}), "0x80000200")


def test_automatic_addresses_use_the_size_of_each_block() -> None:
    """Sem `size` vale o do carregador; CLINT e PLIC não saem."""
    blocks = {
        "CLINT": {"base": "auto", "size": "64K"},
        "VIDEO": {"base": "auto", "kind": "video"},
        "LEDR": {"base": "auto", "kind": "gpio"},
    }
    check_equal(
        place_automatic(blocks, {"VIDEO": 0x40000, "LEDR": 0x280}),
        {"CLINT": "0xE0000000", "VIDEO": "0x80040000", "LEDR": "0x80000400"},
    )


@pytest.mark.usefixtures("passing")
def test_apply_accepts_auto_in_the_address_field(tmp_path: Path) -> None:
    """`auto` escrito só no `base` de um bloco que já existe."""
    root = _project(tmp_path)
    _apply(root, _set("peripherals.TIMER0", {"kind": "timer", "base": "auto"}))
    _apply(root, _set("peripherals.TIMER0.base", "auto"))
    data = yaml.safe_load((root / FILE).read_text())
    check_not_in("auto", str(data["peripherals"]["TIMER0"]["base"]))


@pytest.mark.parametrize("sibling", [None, 1, "x", []])
def test_apply_reports_a_block_beside_auto_that_is_not_a_mapping(
    tmp_path: Path, sibling: object
) -> None:
    """O erro sai pela conferência, e não como `AttributeError`."""
    root = _project(tmp_path)
    with pytest.raises(ApiError) as refused:
        _apply(
            root,
            _set("peripherals.B", sibling),
            _set("peripherals.TIMER0", {"kind": "timer", "base": "auto"}),
            dry_run=True,
        )
    check_equal(refused.value.code, "check_failed")
    check_in(
        "peripherals.B must be a mapping",
        str([item.message for item in refused.value.problems]),
    )


def test_a_config_pkg_still_to_generate_only_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Salvar sem gerar não é erro; os outros desencontros são."""
    found = [
        memory_map.Mismatch("config-pkg", "a.vhd", "out of date: DATA_END"),
        memory_map.Mismatch("config-pkg", "a.vhd", "V-I2 needs Zifencei"),
    ]

    def empty_platform(_platform: Path) -> dict[str, Any]:
        return {}

    def mismatches(
        _platform: Path, _root: Path
    ) -> tuple[int, list[memory_map.Mismatch]]:
        return 2, found

    def no_board(_platform: Path, _root: Path) -> list[object]:
        return []

    def rendered(_platform: Path, _root: Path) -> Checked:
        return Checked(())

    monkeypatch.setattr(memory_map, "load_platform", empty_platform)
    monkeypatch.setattr(memory_map, "check_memory_map", mismatches)
    monkeypatch.setattr(problems.board_check, "check_platform_file", no_board)
    monkeypatch.setattr(problems, "_render", rendered)
    checked = problems.check_platform(tmp_path / "platform.yaml", tmp_path)
    check_equal(
        [item.severity for item in checked.problems], ["warning", "error"]
    )


@pytest.mark.usefixtures("passing")
def test_apply_accepts_auto_in_the_memory_addresses(tmp_path: Path) -> None:
    """`auto` vira o endereço que o carregador daria sem `base`."""
    root = _project(tmp_path)
    _apply(
        root,
        _set("memory.instructions.0.on_bus", True),
        _set("memory.data.0.on_bus", True),
        _set("memory.instructions.0.base", "auto"),
        _set("memory.data.0.base", "auto"),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_equal(data["memory"]["instructions"][0]["base"], 0x00001000)
    check_equal(data["memory"]["data"][0]["base"], 0x40000000)


@pytest.mark.usefixtures("passing")
def test_apply_updates_what_follows(tmp_path: Path) -> None:
    """RAM, FLASH, relógio, console, `paths.yaml` e `config.yaml`."""
    root = _project(tmp_path)
    done = _apply(
        root,
        _set("memory.data.0.size", "32K"),
        _set("memory.data.0.type", "emulated"),
        _set("memory.instructions.0.size", "32K"),
        _set("console", "pins"),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_equal(data["reserved"]["tohost"]["base"], 0x40007FE8)
    check_equal(data["instr_banks"]["banks"][1]["base"], 0x00005000)
    check_not_in("mem", data["clocks"])
    config = yaml.safe_load((root / FOLDER / "config.yaml").read_text())
    check_equal(config["extends"], "../../../Platform/config/onchip.yaml")
    check_in("Platform/runtime/pins/stdio.c", config["paths"]["sources"])
    paths = yaml.safe_load((root / "paths.yaml").read_text())
    check_equal(
        paths["provides"]["x_board"]["requires"],
        ["Platform/soc", "x_map", "Memory/boot_memory"],
    )
    check_in(["clocks", "mem"], done["derived"])
    check_equal(len(done["files"]), 3)


@pytest.mark.usefixtures("passing")
def test_the_clint_and_the_video_bring_their_sections(
    tmp_path: Path,
) -> None:
    """Entrando o CLINT, o PLIC e o vídeo; depois saindo."""
    root = _project(tmp_path)
    _apply(
        root,
        _set("peripherals.CLINT", {"base": "0xE0000000", "size": "64K"}),
        _set("peripherals.PLIC", {"base": "0xF0000000", "size": "4M"}),
        _set("peripherals.VIDEO", {"kind": "video", "base": "auto"}),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_in("Interrupts", data["core"]["extensions"])
    check_equal(
        data["interrupts"]["sources"], [{"name": "UART_JTAG", "id": 2}]
    )
    check_equal(data["io"]["video"]["fb_width"], 320)
    check_in("VIDEO", data["peripherals"])
    _apply(
        root,
        Change("delete", ("peripherals", "CLINT")),
        Change("delete", ("peripherals", "PLIC")),
        Change("delete", ("peripherals", "VIDEO")),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_not_in("interrupts", data)
    check_not_in("Interrupts", data["core"]["extensions"])
    check_equal(data["io"], {})


@pytest.mark.usefixtures("passing")
def test_the_host_words_follow_the_last_data_memory(tmp_path: Path) -> None:
    """Com várias memórias de dados, as palavras seguem a última."""
    root = _project(tmp_path)
    first = {"type": "emulated", "base": "0x40000000", "size": "64K"}
    second = {"type": "sdram", "size": "64K"}
    _apply(root, _set("memory.data", [first, second]))
    data = yaml.safe_load((root / FILE).read_text())
    check_equal(data["reserved"]["tohost"]["base"], 0x4001FFE8)
    check_in("mem", data["clocks"])


@pytest.mark.usefixtures("passing")
def test_the_host_words_follow_the_highest_data_memory(
    tmp_path: Path,
) -> None:
    """Com as bases soltas, as palavras seguem a de maior endereço."""
    root = _project(tmp_path)
    low = {"type": "emulated", "base": "0x40000000", "size": "64K"}
    high = {"type": "sdram", "base": "0x44000000", "size": "64K"}
    _apply(
        root,
        _set("memory.instructions.0.on_bus", True),
        _set("memory.data", [high | _BUS, low | _BUS]),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_equal(data["reserved"]["tohost"]["base"], 0x4400FFE8)
    shown = edit.show(root, FILE).data
    roles = shown["resolved"]["data_roles"]
    check_equal(roles["host_words_and_stack"], 0)


@pytest.mark.usefixtures("passing")
def test_a_field_the_request_wrote_is_not_derived(tmp_path: Path) -> None:
    """A escolha explícita vence a derivada."""
    root = _project(tmp_path)
    done = _apply(
        root,
        _set("memory.data.0.size", "32M"),
        _set("reserved.tohost.base", "0x40000008"),
    )
    data = yaml.safe_load((root / FILE).read_text())
    check_equal(data["reserved"]["tohost"]["base"], 0x40000008)
    check_equal(data["reserved"]["stdout"]["base"], 0x43FFFBE0)
    check_equal(done["derived"], [])


@pytest.mark.usefixtures("passing")
def test_a_dry_run_writes_nothing(tmp_path: Path) -> None:
    """A resposta mostra o resultado, o disco fica como estava."""
    root = _project(tmp_path)
    done = _apply(root, _set("memory.data.0.size", "32M"), dry_run=True)
    check_false(done["applied"])
    check_equal(done["files"], [])
    check_equal((root / FILE).read_text(), PLATFORM)
    check_equal(len(list((root / FOLDER).iterdir())), 2)


def test_a_result_with_errors_is_not_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Os achados vão na falha e o arquivo fica."""
    root = _project(tmp_path)
    found = Checked((Problem("error", "ruim"),))

    def fail(platform: Path, root: Path) -> Checked:
        check(platform.is_file() and root.is_dir())
        return found

    monkeypatch.setattr(edit, "check_platform", fail)
    with pytest.raises(ApiError) as failure:
        _apply(root, _set("console", "pins"))
    check_equal(failure.value.code, "check_failed")
    check_equal(failure.value.problems, found.problems)
    check_equal((root / FILE).read_text(), PLATFORM)


def test_a_stale_revision_and_a_bad_path_are_refused(tmp_path: Path) -> None:
    """O app é avisado quando o arquivo mudou ou não existe."""
    root = _project(tmp_path)
    with pytest.raises(ApiError, match="changed"):
        _apply(root, revision="sha256:0")
    for relative in ("../fora.yaml", "src/nada.yaml"):
        with pytest.raises(ApiError, match="no platform file"):
            edit.show(root, relative)


def test_the_problems_name_their_rule_and_peripheral() -> None:
    """O código e o caminho saem da mensagem."""
    found = problem("G-5 peripheral LEDR: groups")
    check_equal((found.code, found.path), ("G-5", ("peripherals", "LEDR")))
    check_equal(problem("algo").as_json()["path"], None)
    check_false(Checked((found,)).passed)


def test_a_platform_of_another_repository_is_left_alone(
    tmp_path: Path,
) -> None:
    """Só as plataformas criadas pelo comando são reescritas."""
    root = _project(tmp_path)
    document = {"top": "Insper-RISC-V/de0_cv_board"}
    check_equal(
        project_files.requires_update(root, document, {"a.vhd": ""}), None
    )
    config = root / FOLDER / "config.yaml"
    config.write_text("extends: x\n")
    found = project_files.config_update(root / FILE, root, document)
    check_equal(found, None)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("[", "invalid_request"),
        ("[1]", "invalid_request"),
        ('{"schema_version": 2}', "unsupported_schema"),
        ('{"schema_version": 1}', "invalid_spec"),
        (
            '{"schema_version": 1, "name": "a", "target": "fpga", "x": 1}',
            "invalid_spec",
        ),
        (
            '{"schema_version": 1, "name": "a/b", "target": "fpga"}',
            "invalid_spec",
        ),
        (
            '{"schema_version": 1, "name": "a", "target": "fpga", '
            '"software": "yes"}',
            "invalid_spec",
        ),
        (
            '{"schema_version": 1, "name": "a", "target": "fpga", '
            '"peripherals": ["uart", "UART"]}',
            "invalid_spec",
        ),
    ],
)
def test_a_bad_spec_says_why(text: str, code: str) -> None:
    """Cada recusa tem o seu código."""
    with pytest.raises(ApiError) as failure:
        spec_file.read_spec(text)
    check_equal(failure.value.code, code)


def test_a_spec_is_read() -> None:
    """Os campos viram as escolhas do projeto."""
    found = spec_file.read_spec(
        json.dumps(
            {
                "schema_version": 1,
                "name": "Meu Projeto",
                "target": "fpga",
                "board": "de0-cv",
                "data": "64K",
                "dcache_bits": 0,
                "peripherals": ["CLINT"],
                "generate": False,
            }
        )
    )
    check_equal(found.spec.name, "meu-projeto")
    check_equal((found.spec.data_bytes, found.spec.dcache_bits), (65536, 0))
    check_equal(found.spec.peripherals, ("clint",))
    check_false(found.generate)


def test_the_local_base_is_fetched_updated_and_copied(
    tmp_path: Path,
) -> None:
    """A cópia local é um espaço de trabalho e vira o de um projeto."""
    platform_source(tmp_path / "remote")
    source = str(tmp_path / "remote/Platform")
    folder = tmp_path / "base"
    check_equal(base.status(folder, remote=True)["present"], False)
    with pytest.raises(ApiError, match="fetch it first"):
        base.update(folder)
    base.fetch(folder, source)
    with pytest.raises(ApiError, match="already exists"):
        base.fetch(folder, source)
    before = base.status(folder, remote=True)
    check_equal(before["update_available"], False)
    check_equal(len(before["modules"]), 4)
    remote = tmp_path / "remote/Platform"
    (remote / "new").write_text("x")
    git(remote, "add", "new")
    git(remote, "commit", "--quiet", "-m", "new")
    check_equal(base.status(folder, remote=True)["update_available"], True)
    base.update(folder)
    check_equal(base.status(folder, remote=False)["update_available"], None)
    base.copy_base(folder, tmp_path / "p" / "hardware")
    check((tmp_path / "p/hardware/Platform/new").is_file())


def test_the_default_base_follows_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A variável vence a pasta de cache."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    monkeypatch.delenv("RISCV_TOOLS_BASE", raising=False)
    check_equal(base.default_base(), tmp_path / "riscv-tools" / "base")
    monkeypatch.setenv("RISCV_TOOLS_BASE", "/x")
    check_equal(base.default_base(), Path("/x"))


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, dict[str, Any]]:
    """Roda um comando do contrato e lê o documento impresso."""
    monkeypatch.setattr("sys.argv", ["riscv-tools", *args])
    with pytest.raises(SystemExit) as stop:
        cli.main()
    document = cast("dict[str, Any]", json.loads(capfd.readouterr().out))
    return cast("int", stop.value.code), document


def test_describe_lists_the_boards_and_the_profiles(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """O documento tem o envelope e os campos do contrato."""
    root = workspace_of(tmp_path)
    status, found = _run(monkeypatch, capfd, "--root", str(root), "describe")
    check_equal((status, found["ok"], found["schema_version"]), (0, True, 1))
    data = found["data"]
    board = data["boards"][0]
    check_equal(board["name"], "de0-cv")
    check_equal(board["memories"]["sdram"]["bytes"], 64 * 1024 * 1024)
    check_equal(board["defaults"]["memory"]["data"]["type"], "sdram")
    check_in("leds", [item["offer"] for item in board["peripherals"]])
    check_in("rv32im", data["profiles"]["valid"])
    check_equal(data["profiles"]["extra_implies"]["C"], ["Zca"])
    fixed = {p["name"]: p for p in data["profiles"]["riscv_profiles"]}
    check_in("Zcmp", fixed["MC200-32"]["requires"])
    check_equal(
        fixed["MC200-32"]["parameters"], {"PRIV_PMP_ENTRIES": ["16", "64"]}
    )
    knobs = {p["name"]: p for p in data["profiles"]["parameters"]}
    check_equal(knobs["MUL_IMPL"]["default"], "FPGA_DSP")
    check_equal(knobs["DBG_TRACE_SINK"]["planned_values"], ["SMEM"])
    check_in("ps2", [item["kind"] for item in data["peripheral_kinds"]])
    check_equal(data["source"]["kind"], "workspace")
    check_equal(data["limits"]["emulated_storage"], ["block"])
    check_equal(data["limits"]["onchip_storage"], ["block"])
    check_equal(data["limits"]["boot_storage"], ["block"])
    support = board["memory_support"]
    check_equal(support["boot"], {"storage": ["block"]})
    check_equal(support["logic"], None)
    check_equal(data["limits"]["onchip_first_with_bus"], True)
    check_equal(data["limits"]["data_free_base"], True)
    check_equal(data["limits"]["data_holes"], True)


def test_describe_offers_the_memory_in_logic_with_both_components(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`lut` só aparece com a memória em lógica e a FLASH em lógica."""
    root = workspace_of(tmp_path)
    paths = root / "Memory/paths.yaml"
    lut = "  lut_ram:\n    requires: []\n    sources: [lut_ram.vhd]\n"
    flash = "  lut_flash:\n    requires: [lut_ram]\n    sources: [lf.vhd]\n"
    paths.write_text(paths.read_text() + lut)
    write(root / "Memory/lut_ram.vhd", "entity lut_ram is end;\n")
    _, found = _run(monkeypatch, capfd, "--root", str(root), "describe")
    check_equal(found["data"]["limits"]["emulated_storage"], ["block"])
    paths.write_text(paths.read_text() + flash)
    write(root / "Memory/lf.vhd", "entity lut_flash is end;\n")
    _, found = _run(monkeypatch, capfd, "--root", str(root), "describe")
    both = ["block", "lut"]
    limits = found["data"]["limits"]
    for key in ("emulated_storage", "onchip_storage", "boot_storage"):
        check_equal(limits[key], both)
    support = found["data"]["boards"][0]["memory_support"]
    check_equal(support["boot"], {"storage": both})
    types = {t["type"]: t["storage"] for t in support["data"]["types"]}
    check_equal(types["onchip"], both)
    check_equal(types["emulated"], both)
    check_equal(types["sdram"], ["block"])
    check_equal(support["logic"]["mlab"], True)
    check_equal(support["logic"]["data_host_access"], False)


def test_a_failure_is_a_document_too(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Sem cópia local, `describe` responde `base_missing`."""
    status, found = _run(
        monkeypatch, capfd, "describe", "--base", str(tmp_path / "nada")
    )
    check_equal((status, found["ok"]), (1, False))
    check_equal(found["error"]["code"], "base_missing")


def test_show_and_the_commands_of_the_platform(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`platform apply` sem `--changes` é um pedido inválido."""
    root = _project(tmp_path)
    args = ("--root", str(root), "platform")
    status, found = _run(
        monkeypatch, capfd, *args, "apply", "--platform", FILE
    )
    check_equal((status, found["error"]["code"]), (1, "invalid_request"))
    status, found = _run(monkeypatch, capfd, *args, "show")
    check_equal(found["error"]["code"], "invalid_request")


def test_new_project_with_a_spec_answers_in_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """A placa desconhecida sai com o código do contrato."""
    root = workspace_of(tmp_path / "hardware")
    spec = tmp_path / "spec.json"
    spec.write_text(
        '{"schema_version": 1, "name": "a", "target": "fpga", "board": "n"}'
    )
    status, found = _run(
        monkeypatch,
        capfd,
        "new-project",
        "--spec",
        str(spec),
        "--repo",
        str(root),
    )
    check_equal((status, found["error"]["code"]), (1, "unknown_board"))


@pytest.mark.usefixtures("passing")
def test_a_simulation_turns_its_generics_with_the_peripherals(
    tmp_path: Path,
) -> None:
    """O `apply` mantém o `sim.parameters` de um projeto simulado."""
    root = _project(tmp_path)
    (root / FILE).write_text(
        PLATFORM.replace("boards: [de0-cv]", "target: simulation")
    )
    config = root / FOLDER / "config.yaml"
    config.write_text(
        "# created by `riscv-tools new-project`\n"
        "sim:\n  targets: [a]\n  parameters:\n    HAS_KEYS: 'true'\n"
    )
    _apply(root, _set("peripherals.SWITCHES", {"base": "0x90000000"}))
    found = yaml.safe_load(config.read_text())["sim"]["parameters"]
    check_equal(found, {"HAS_SWITCHES": "true", "HAS_UART_JTAG": "true"})


@pytest.mark.usefixtures("passing")
def test_the_app_reads_and_writes_a_field_with_its_new_name(
    tmp_path: Path,
) -> None:
    """O `describe` traz `opt_flow_control` e a edição o grava."""
    root = _project(tmp_path)
    file = root / FILE
    bus = "\n      on_bus: true\n"
    reached = PLATFORM.replace("- type: emulated\n", "- type: emulated" + bus)
    reached = reached.replace("# the SDRAM\n", "# the SDRAM" + bus)
    file.write_text(
        reached
        + "  SERIAL:\n    kind: uart\n    base: 0xA0000000\n"
        + "    opt_flow_control: true\n"
    )
    shown = edit.show(root, FILE).data["document"]["peripherals"]["SERIAL"]
    check_equal(shown["opt_flow_control"], True)
    done = _apply(
        root, _set("peripherals.SERIAL.opt_flow_control", value=False)
    )
    entry = done["document"]["peripherals"]["SERIAL"]
    check_equal(entry["opt_flow_control"], False)
    written = yaml.safe_load(file.read_text())["peripherals"]["SERIAL"]
    check_equal(written["opt_flow_control"], False)


@pytest.mark.parametrize(
    "change",
    [
        ("memory", 3),
        ("memory", "x"),
        ("memory.instructions", 3),
        ("memory.data", True),
        ("peripherals", 3),
        ("core", "x"),
    ],
)
def test_apply_refuses_a_section_of_another_type(
    tmp_path: Path, change: tuple[str, object]
) -> None:
    """Sai `invalid_request`, dentro do envelope, sem traceback."""
    root = _project(tmp_path)
    with pytest.raises(ApiError, match="must be"):
        _apply(root, _set(*change))
