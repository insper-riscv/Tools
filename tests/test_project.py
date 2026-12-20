"""Testes dos comandos project e dos arquivos do new-project."""

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest
from support import (
    MEMORY_TEXT,
    check,
    check_equal,
    check_false,
    check_in,
    check_not_in,
    fake_which,
)

from riscv_tools import cli
from riscv_tools.process import QUICK, run_tool
from riscv_tools.project import (
    Check,
    Manifest,
    board_idcode,
    build_command,
    check_cable,
    check_files,
    check_quartus,
    config_of_tests,
    find_manifest,
    flash_command,
    flash_folder,
    passed,
    read_manifest,
    render,
    render_base_help,
    render_tests_help,
    write_launcher,
    write_manifest,
)
from riscv_tools.project.tests_help import header_sed, header_values

MANIFEST = Manifest(
    "Demo Ação 64K", "demo-64k", "demo-board", "Insper-RISC-V", "src/f/demo"
)
PLATFORM: dict[str, Any] = {
    "regions": [
        {"name": "DATA", "base": 0x40000000, "size": "64K", "kind": "ram"},
    ],
    "reserved": {
        "stdout": {"base": 0x4000FBE0},
        "tohost": {"base": 0x4000FFE8},
    },
    "instr_banks": {
        "banks": [
            {"name": "A", "base": 0x1000, "size": "32K"},
            {"name": "B", "base": 0x9000, "size": "32K"},
        ]
    },
}


def _project(root: Path) -> Path:
    """Grava uma pasta de projeto com o manifesto e as plataformas."""
    write_manifest(root, MANIFEST)
    folder = root / "Insper-RISC-V/src/f/demo"
    folder.mkdir(parents=True)
    (folder / "config.yaml").write_text("quartus: {}\n")
    (folder / "platform.yaml").write_text(
        "platform: demo-64k\n" + MEMORY_TEXT + "reserved:\n"
        "  stdout:\n    base: 0x4000FBE0\n"
        "  tohost:\n    base: 0x4000FFE8\n"
    )
    return root


def test_the_manifest_is_written_and_read_back(tmp_path: Path) -> None:
    """Os quatro campos sobrevivem à ida e volta pelo arquivo."""
    path = write_manifest(tmp_path, MANIFEST)
    check_equal(path.name, "project.yaml")
    check_equal(read_manifest(path), MANIFEST)


def test_the_manifest_is_found_from_a_folder_inside(tmp_path: Path) -> None:
    """A busca sobe de uma subpasta até o projeto."""
    write_manifest(tmp_path, MANIFEST)
    inner = tmp_path / "Insper-RISC-V/src"
    inner.mkdir(parents=True)
    folder, manifest = find_manifest(inner)
    check_equal(folder, tmp_path)
    check_equal(manifest.name, "Demo Ação 64K")
    check_equal(manifest.slug, "demo-64k")


def test_a_missing_or_incomplete_manifest_is_an_error(tmp_path: Path) -> None:
    """Sem arquivo, ou sem um campo, a mensagem diz o que fazer."""
    with pytest.raises(FileNotFoundError, match="new-project"):
        find_manifest(tmp_path)
    (tmp_path / "project.yaml").write_text("name: x\n")
    with pytest.raises(ValueError, match="board"):
        read_manifest(tmp_path / "project.yaml")


def test_the_launcher_mounts_the_quartus_and_shares_the_network(
    tmp_path: Path,
) -> None:
    """O script é executável, é shell válido e empresta ferramentas."""
    path = write_launcher(tmp_path)
    text = path.read_text()
    check(os.access(path, os.X_OK))
    check_in("--network host --userns=host", text)
    check_in('-v "$QUARTUS_ROOT":"$QUARTUS_ROOT":ro', text)
    check_in("/opt/altera_lite", text)
    check_in("QUARTUS_VERSION:-25.1std", text)
    check_in("-e QUARTUS_ROOT -e QUARTUS_VERSION", text)
    check_in("$QUARTUS_VERSION/quartus/bin", text)
    done = run_tool(["sh", "-n", str(path)], check=False, timeout=QUICK)
    check_equal(done.returncode, 0)


def test_build_stops_after_the_chosen_quartus_step(tmp_path: Path) -> None:
    """O comando é `program --stop-after` na config da plataforma."""
    command = build_command(tmp_path, MANIFEST, "map")
    check_equal(command[-3:], ["program", "--stop-after", "map"])
    check_in("src/f/demo/config.yaml", command)
    check_equal(command[command.index("--board") + 1], "demo-board")
    with pytest.raises(ValueError, match="stop-after"):
        build_command(tmp_path, MANIFEST, "synth")


def test_flash_holds_the_lock_of_the_board(tmp_path: Path) -> None:
    """O programa roda dentro de `board lock --wait` na mesma placa."""
    config = config_of_tests(tmp_path, MANIFEST)
    config.parent.mkdir(parents=True)
    config.write_text("paths: {}\n")
    image = tmp_path / "p.mif"
    command = flash_command(tmp_path, MANIFEST, image)
    split = command.index("--")
    outer, inner = command[:split], command[split + 1 :]
    check_equal(outer[-4:], ["lock", "--board", "demo-board", "--wait"])
    check_equal(inner[-2:], ["program", str(image.resolve())])
    check_equal(inner[inner.index("--config") + 1], str(config))
    check_equal(inner[inner.index("--root") + 1], str(tmp_path / "Tests"))


def test_flash_needs_the_tests_to_be_prepared(tmp_path: Path) -> None:
    """Sem a configuração do Tests, o flash diz como prepará-la."""
    with pytest.raises(FileNotFoundError, match="project help"):
        flash_command(tmp_path, MANIFEST, tmp_path / "p.mif")


def _base(root: Path) -> Manifest:
    """Faz o workspace de um projeto montar a base da Platform."""
    manifest = Manifest("Demo", "demo", "demo-board", "hardware", "src/f/demo")
    (root / "hardware/Platform").mkdir(parents=True)
    (root / "hardware/Platform/paths.yaml").write_text("{}\n")
    return manifest


def test_flash_on_the_platform_base_needs_no_tests(tmp_path: Path) -> None:
    """O projeto programa com a própria configuração."""
    manifest = _base(tmp_path)
    command = flash_command(tmp_path, manifest, tmp_path / "p.mif")
    inner = command[command.index("--") + 1 :]
    check_equal(inner[inner.index("--root") + 1], str(tmp_path / "hardware"))
    check_equal(inner[inner.index("--config") + 1], "src/f/demo/config.yaml")
    check_equal(flash_folder(tmp_path, manifest), tmp_path / "hardware")


def test_a_project_without_a_board_cannot_flash(tmp_path: Path) -> None:
    """Uma simulação ou um ASIC não têm o que programar."""
    manifest = Manifest("Sim", "sim", "", "hardware", "src/simulation/sim")
    with pytest.raises(ValueError, match="no board"):
        flash_command(tmp_path, manifest, tmp_path / "p.mif")


@pytest.mark.parametrize(
    ("target", "present", "absent"),
    [
        (None, "./rt project flash", "asic check"),
        ("simulation", "sim --only", "project flash"),
        ("asic", "asic check", "project flash"),
    ],
)
def test_the_base_help_follows_the_target(
    target: str | None, present: str, absent: str
) -> None:
    """Cada alvo tem os próprios passos, e nenhum pede o Tests."""
    platform: dict[str, Any] = {"target": target} if target else {}
    for language, program in (("pt", "meu-programa"), ("en", "my-program")):
        text = render_base_help(language, MANIFEST, platform)
        check_in(present, text)
        check_in(f"tests/c/{program}/src.c", text)
        check_not_in(absent, text)
        check_not_in("Tests", text)


def test_the_project_command_prints_the_base_help(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Na base da Platform, `help` mostra como compilar um programa."""
    write_manifest(tmp_path, _base(tmp_path))
    folder = tmp_path / "hardware/src/f/demo"
    folder.mkdir(parents=True)
    (folder / "platform.yaml").write_text("platform: demo\n" + MEMORY_TEXT)
    argv = ["riscv-tools", "project", "help", "--dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", argv)
    cli.main()
    out = capsys.readouterr().out
    check_in("--config hardware/src/f/demo/config.yaml compile", out)


def test_the_files_of_the_platform_are_checked(tmp_path: Path) -> None:
    """Os dois arquivos achados passam. O ausente falha orientando."""
    _project(tmp_path)
    check(all(c.ok for c in check_files(tmp_path, MANIFEST)))
    (tmp_path / "Insper-RISC-V/src/f/demo/config.yaml").unlink()
    failed = [c for c in check_files(tmp_path, MANIFEST) if not c.ok]
    check_equal(len(failed), 1)
    check_in("create the project again", failed[0].detail)


def test_the_quartus_tools_are_looked_up_on_the_path() -> None:
    """Ferramenta que a busca não acha falha dizendo como obtê-la."""
    found = {"quartus_sh": "/q/quartus_sh", "jtagconfig": "/q/jtagconfig"}
    results = {c.name: c for c in check_quartus(found.get)}
    check(results["quartus_sh"].ok)
    check_false(results["quartus_pgm"].ok)
    check_in("./rt", results["quartus_pgm"].detail)


def test_a_missing_cable_is_a_warning_not_a_failure() -> None:
    """O cabo é opcional. Compilar não precisa de placa."""
    seen = check_cable(lambda: "1) USB-Blaster [3-5]\n  02B050DD 5CE")
    check(seen.ok)
    check_equal(seen.detail, "1) USB-Blaster [3-5]")
    absent = check_cable(lambda: "No JTAG hardware available")
    check_false(absent.ok)
    check_in("warning", render([absent]))
    check(passed([absent]))
    check_false(passed([Check("quartus_sh", False, "missing")]))


def test_the_header_constants_follow_the_platform() -> None:
    """Fim da RAM, palavras do host e bancos viram header e sed."""
    values = header_values(PLATFORM)
    check_equal(values["RV_DATA_END"], "0x40010000")
    check_equal(values["RV32_TOHOST"], "0x4000FFE8")
    check_equal(values["RV32_BANK_B_BASE"], "0x00009000")
    text = header_sed(values, "x/rv32_platform.h")
    check_in("sed -i -E", text)
    check_in("\\1" + "0x40010000", text)
    check_in("x/rv32_platform.h", text)


def test_the_tests_help_names_the_project_and_the_program() -> None:
    """A ajuda usa os nomes do projeto e há os dois idiomas."""
    pt = render_tests_help("pt", MANIFEST, PLATFORM)
    check_in("config.platform-demo-64k.yaml", pt)
    check_in("--only meu-programa", pt)
    check_in("0x4000FFE8", pt)
    en = render_tests_help("en", MANIFEST, PLATFORM)
    check_in("my-program", en)
    check_not_in("meu-programa", en)


def test_the_project_command_runs_build_in_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`project build` roda `program --stop-after sta` no repo."""
    _project(tmp_path)
    seen: dict[str, Any] = {}

    def fake(command: list[str], **kw: Any) -> Any:
        seen["command"], seen["cwd"] = command, kw["cwd"]
        return subprocess.CompletedProcess[str](command, 0)

    monkeypatch.setattr("riscv_tools.process.subprocess.run", fake)
    fake_which(monkeypatch)
    monkeypatch.setattr(
        "sys.argv", ["riscv-tools", "project", "build", "--dir", str(tmp_path)]
    )
    cli.main()
    check_equal(seen["cwd"], tmp_path / "Insper-RISC-V")
    check_equal(seen["command"][-2:], ["--stop-after", "sta"])


def test_flash_without_an_image_exits_with_status_one(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`project flash` precisa do .mif de um programa."""
    _project(tmp_path)
    argv = ["riscv-tools", "project", "flash", "--dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 1)
    check_in(".mif", capsys.readouterr().err)


def test_the_project_command_needs_a_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Fora de um projeto o comando diz como criar um."""
    argv = ["riscv-tools", "project", "doctor", "--dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 1)
    check_in("new-project", capsys.readouterr().err)


def test_the_project_command_prints_the_tests_help(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`project help` imprime o passo a passo com os valores."""
    _project(tmp_path)
    argv = ["riscv-tools", "project", "help", "--dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", argv)
    cli.main()
    out = capsys.readouterr().out
    check_in("Rodar os testes", out)
    check_in("0x40010000", out)


JTAG = (
    "1) USB-Blaster [1-2]\n  02B050DD   5CE(BA4|FA4)\n\n"
    "2) USB-Blaster [1-3]\n  020F70DD   10CL120(Y|Z)/EP3C120/..\n"
)


def test_the_cable_is_found_by_the_idcode_of_the_board() -> None:
    """Com várias placas, vence o cabo que lista o IDCODE do FPGA."""
    seen = check_cable(lambda: JTAG, idcode="020F70DD")
    check(seen.ok)
    check_in("USB-Blaster [1-3]", seen.detail)
    absent = check_cable(lambda: JTAG, idcode="031050DD")
    check_false(absent.ok)
    check_in("031050DD", absent.detail)


def test_the_idcode_comes_from_the_board_catalog(tmp_path: Path) -> None:
    """A entrada `fpga` da cadeia dá o IDCODE, em maiúsculas."""
    folder = tmp_path / "boards/demo-board"
    folder.mkdir(parents=True)
    (folder / "board.yaml").write_text(
        "jtag:\n  chain:\n"
        "    - {name: hps, idcode: '4BA00477'}\n"
        "    - {name: fpga, idcode: '02b050dd', fpga: true}\n"
    )
    check_equal(board_idcode(tmp_path, "demo-board"), "02B050DD")
    check(board_idcode(tmp_path, "other") is None)


def test_the_launcher_takes_the_same_lock_as_the_host(tmp_path: Path) -> None:
    """A pasta de locks e o nome do host chegam ao contêiner."""
    text = write_launcher(tmp_path).read_text()
    check_in("-v /tmp:/tmp", text)
    check_in(
        "export QUARTUS_ROOT QUARTUS_VERSION QUARTUS_BIN RISCV_TOOLS_HOST",
        text,
    )
    check_in("hostname -s", text)


def test_an_old_manifest_without_slug_uses_the_name(tmp_path: Path) -> None:
    """Um `project.yaml` de antes do slug continua valendo."""
    path = tmp_path / "project.yaml"
    path.write_text(
        "name: demo-64k\nboard: b\nrepo: R\nplatform: src/f/demo\n"
    )
    check_equal(read_manifest(path).slug, "demo-64k")


def test_a_manifest_slug_that_is_not_an_identifier_is_refused(
    tmp_path: Path,
) -> None:
    """O slug nomeia arquivos, logo um caminho nele é erro."""
    path = tmp_path / "project.yaml"
    path.write_text(
        "name: x\nslug: ../../etc\nboard: b\nrepo: R\nplatform: p\n"
    )
    with pytest.raises(ValueError, match="identifier"):
        read_manifest(path)


def test_a_project_without_a_board_cannot_build(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Simulação ou ASIC não têm projeto Quartus para compilar."""
    write_manifest(
        tmp_path,
        Manifest("Sim", "sim", "", "hardware", "src/simulation/sim"),
    )

    def fake(command: list[str], **_kw: Any) -> Any:
        return subprocess.CompletedProcess[str](command, 0)

    monkeypatch.setattr("riscv_tools.process.subprocess.run", fake)
    fake_which(monkeypatch)
    monkeypatch.setattr(
        "sys.argv", ["riscv-tools", "project", "build", "--dir", str(tmp_path)]
    )
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 1)
    check_in("no board", capsys.readouterr().err)


def test_the_launcher_drops_privileges(tmp_path: Path) -> None:
    """O contêiner não ganha capability nem pode elevar privilégios."""
    text = write_launcher(tmp_path).read_text()
    check_in("--security-opt=no-new-privileges", text)
    check_in("--cap-drop all", text)


def test_the_launcher_home_is_private_to_the_user(tmp_path: Path) -> None:
    """O HOME do contêiner é do usuário, não fica no /tmp."""
    fake = tmp_path / "bin" / "docker"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
    fake.chmod(0o755)
    project = tmp_path / "project"
    project.mkdir()
    done = run_tool(
        ["sh", str(write_launcher(project)), "project", "doctor"],
        check=True,
        timeout=QUICK,
        capture_output=True,
        text=True,
        env={
            "HOME": str(tmp_path / "home"),
            "PATH": f"{fake.parent}:{os.environ['PATH']}",
            "QUARTUS_ROOT": str(tmp_path / "quartus"),
        },
    )
    private = tmp_path / "home" / ".cache" / "riscv-tools" / "home"
    check_in(f"\n{private}:/home/rt\n", done.stdout)
    check_in("\nHOME=/home/rt\n", done.stdout)
    check_equal(private.stat().st_mode & 0o777, 0o700, "mode")
