"""Testes do new_project e do subcomando `new-project`."""

from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from new_project_support import (
    git,
    platform_source,
    workspace_of,
)

from riscv_tools import cli
from riscv_tools.board_generate.core import Generated, GenerateRequest
from riscv_tools.new_project import (
    ProjectSpec,
    check_title,
    create_platform,
    generation_steps,
    parse_cache,
    parse_size,
    slugify,
    validate,
)
from riscv_tools.new_project import build as build_module
from riscv_tools.new_project.fetch import MODULES, fetch_workspace
from riscv_tools.new_project.layout import instr_banks, reserved_bases
from riscv_tools.new_project.register import (
    NewComponent,
    new_paths,
    register_paths,
)
from riscv_tools.new_project.requires import top_requires
from riscv_tools.project.doctor import check_files
from riscv_tools.project.manifest import Manifest
from riscv_tools.sim_runner import sim_sources

BOARDS = Path(__file__).parent / "fixtures" / "boards"
NAME = "Demo 64K"
SPEC = ProjectSpec(
    name="demo-64k",
    title=NAME,
    board="de0-cv",
    profile="rv32im",
    instr_bytes=64 * 1024,
    data_bytes=64 * 1024,
    icache_bits=0,
    dcache_bits=16384,
)
TOP = """\
library ieee;
use work.demo_64k_map_pkg.all;
entity top is end entity;
architecture rtl of top is
begin
    soc_inst : entity work.soc;
    boot_inst : entity work.boot_memory;
    pll_inst : component demo_pll;
end architecture;
"""


@pytest.fixture(autouse=True)
def fake_top(monkeypatch: pytest.MonkeyPatch) -> None:
    """Troca a geração do projeto de placa por um topo pequeno."""

    def render(request: GenerateRequest) -> Generated:
        assert request.platform_file.is_file()
        return Generated("n", "f", {"top.vhd": TOP}, [], None)

    monkeypatch.setattr(build_module, "generate", render)


def _platform(root: Path, folder: Path) -> dict[str, Any]:
    """Lê o `platform.yaml` de uma plataforma criada."""
    text = (root / folder / "platform.yaml").read_text(encoding="utf-8")
    return cast("dict[str, Any]", yaml.safe_load(text))


def test_sizes_are_read_in_bytes() -> None:
    """`64K`, `1M` e números simples viram bytes."""
    assert parse_size("64K") == 65536
    assert parse_size("1m") == 1 << 20
    assert parse_size("4096") == 4096


@pytest.mark.parametrize("text", ["", "0", "K", "1G", "-4K", "6.5K"])
def test_a_malformed_size_is_refused(text: str) -> None:
    """Fora dígitos e um K ou M opcional, é erro."""
    with pytest.raises(ValueError, match="size"):
        parse_size(text)


def test_caches_are_a_size_or_off() -> None:
    """`off` e `0` desligam a cache. Um número é o tamanho em bits."""
    assert parse_cache("off") == 0
    assert parse_cache("0") == 0
    assert parse_cache("32768") == 32768
    with pytest.raises(ValueError, match="cache"):
        parse_cache("big")


def test_the_choices_are_checked_against_the_catalog() -> None:
    """Nome, placa, perfil ou tamanho ruins são recusados."""
    boards, profiles = ["de0-cv"], ["rv32im"]
    validate(SPEC, boards, profiles)
    bad: list[tuple[dict[str, Any], str]] = [
        ({"name": "Demo"}, "lower case"),
        ({"title": "a/b"}, "character"),
        ({"board": "other"}, "de0-cv"),
        ({"profile": "rv32x"}, "unknown profile"),
        ({"target": "asic"}, "no board"),
        ({"target": "simulation"}, "no board"),
        ({"instr_bytes": 12288}, "multiple of 8192"),
        ({"instr_bytes": 12288}, "whole 4096-byte sectors"),
        ({"data_bytes": 1000}, "multiple of 4096"),
    ]
    for change, message in bad:
        spec = ProjectSpec(**{**SPEC.__dict__, **change})
        with pytest.raises(ValueError, match=message):
            validate(spec, boards, profiles)


def test_the_host_words_sit_at_the_top_of_the_ram() -> None:
    """`stdout`, `tohost` e `fromhost` seguem o fim da RAM."""
    assert reserved_bases(0x40000000, 64 * 1024) == (
        {
            "stdout": 0x4000FBE0,
            "tohost": 0x4000FFE8,
            "fromhost": 0x4000FFF0,
        }
    )


def test_the_flash_splits_into_two_banks_of_whole_sectors() -> None:
    """Bancos iguais se os setores dividem, senão A leva a sobra."""
    even = instr_banks(0x1000, 64 * 1024, 4096)
    assert [(b.name, b.base, b.size) for b in even][1] == ("B", 0x9000, 32768)
    odd = instr_banks(0x1000, 60 * 1024, 4096)
    assert [b.size for b in odd] == [32768, 28672]


def test_the_platform_is_written_from_the_choices(tmp_path: Path) -> None:
    """Nenhuma plataforma é lida. O arquivo segue a spec e a placa."""
    root = workspace_of(tmp_path)
    created = create_platform(root, SPEC)
    assert created.folder == Path("src/cyclone-v/demo-64k")
    data = _platform(root, created.folder)
    assert data["boards"] == ["de0-cv"]
    assert data["top"] == "Project/demo_64k_board"
    instructions = data["memory"]["instructions"][0]
    assert instructions["size"] == "64K"
    assert "cache" not in instructions
    ram = data["memory"]["data"][0]
    assert (ram["type"], ram["size"]) == ("sdram", "64K")
    assert ram["cache"]["size_bits"] == 16384
    assert data["reserved"]["tohost"]["base"] == 0x4000FFE8
    assert data["clocks"]["mem"]["mhz"] == 100
    assert list(data["peripherals"]) == ["UART"]
    assert not data["io"]
    assert "interrupts" not in data
    assert "Interrupts" not in data["core"]["extensions"]
    assert "bank_specs" in data["generate"]
    boot = root / created.folder / "runtime/boot_memory.S"
    assert '"../../../../Platform/src/boot/boot_core.S"' in boot.read_text()
    config = yaml.safe_load(
        (root / created.folder / "config.yaml").read_text()
    )
    assert config["extends"] == "../../../Platform/config/data-sdram.yaml"
    assert config["paths"]["sources"] == [
        "Platform/runtime/_exit.c",
        "Platform/runtime/jtag/stdio.c",
    ]


def test_the_clint_brings_the_interrupts(tmp_path: Path) -> None:
    """Com o CLINT, um núcleo com CSRs recebe interrupções."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(
        name="demo-i",
        board="de0-cv",
        peripherals=("uart", "clint", "plic"),
    )
    data = _platform(root, create_platform(root, spec).folder)
    for name in ("Interrupts", "Sscofpmf", "AccessFaults"):
        assert name in data["core"]["extensions"]
    assert data["interrupts"]["sources"][0]["name"] == "UART_JTAG"
    assert list(data["peripherals"]) == ["UART", "CLINT", "PLIC"]


def test_the_console_on_pins_takes_its_stdio(tmp_path: Path) -> None:
    """O console escolhe o `stdio` e a fonte do PLIC."""
    root = workspace_of(tmp_path)
    board = root / "Platform/boards/de0-cv/board.yaml"
    board.write_text(
        board.read_text().replace(
            "default: jtag",
            "default: jtag\n  uart: {rx: GPIO_0, tx: GPIO_1}",
        )
    )
    spec = ProjectSpec(
        name="pins",
        board="de0-cv",
        console="pins",
        peripherals=("clint", "plic"),
    )
    folder = create_platform(root, spec).folder
    data = _platform(root, folder)
    assert data["console"] == "pins"
    assert data["interrupts"]["sources"][0] == {"name": "UART", "id": 1}
    config = yaml.safe_load((root / folder / "config.yaml").read_text())
    assert "Platform/runtime/pins/stdio.c" in config["paths"]["sources"]


@pytest.mark.parametrize(
    ("console", "message"),
    [("pins", "no UART on pins"), ("serial", "unknown console")],
)
def test_a_console_the_board_cannot_have_is_refused(
    tmp_path: Path, console: str, message: str
) -> None:
    """A DE0-CV não tem UART em pinos."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(name="x", board="de0-cv", console=console)
    with pytest.raises(ValueError, match=message):
        create_platform(root, spec)


def test_a_core_without_csrs_has_no_interrupts(tmp_path: Path) -> None:
    """O CLINT fica como janela. Zifencei está sempre presente."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(
        name="small",
        board="de0-cv",
        profile="rv32i",
        peripherals=("clint", "plic"),
    )
    data = _platform(root, create_platform(root, spec).folder)
    assert "Zifencei" in data["core"]["extensions"]
    assert "Interrupts" not in data["core"]["extensions"]
    assert "interrupts" not in data


def test_a_hardware_project_has_no_program_files(tmp_path: Path) -> None:
    """Sem software não há configuração, runtime nem fonte de boot."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(name="hw", board="de0-cv", software=False)
    folder = root / create_platform(root, spec).folder
    assert not (folder / "config.yaml").exists()
    assert not (folder / "runtime").exists()
    data = yaml.safe_load((folder / "platform.yaml").read_text())
    assert sorted(data["generate"]) == ["config_pkg", "vhdl"]
    manifest = Manifest("hw", "hw", "de0-cv", ".", "src/cyclone-v/hw")
    found = check_files(root, manifest)
    assert [item.name for item in found] == ["src/cyclone-v/hw/platform.yaml"]


def test_the_components_follow_the_rendered_top(tmp_path: Path) -> None:
    """`requires` lista o que o topo instancia, depois do SoC."""
    root = workspace_of(tmp_path)
    create_platform(root, SPEC)
    data = yaml.safe_load((root / "paths.yaml").read_text())
    assert data["repository"] == "Project"
    assert data["provides"]["demo_64k_board"]["requires"] == [
        "Platform/soc",
        "demo_64k_map",
        "Memory/boot_memory",
    ]
    assert (
        data["provides"]["demo_64k_map"]["sources"][0]
        == "src/cyclone-v/demo-64k/config_pkg.vhd"
    )


def test_a_unit_declared_by_the_files_is_not_required(
    tmp_path: Path,
) -> None:
    """Um pacote que o projeto gera não pede componente algum."""
    root = workspace_of(tmp_path)
    (root / "paths.yaml").write_text(new_paths("Project"))
    files = {
        "top.vhd": "use work.boot_memory.all;",
        "pkg.vhd": "package boot_memory is end;",
    }
    assert top_requires(root, files, ("x",)) == ("x",)


def test_a_second_platform_joins_the_same_paths(tmp_path: Path) -> None:
    """Duas plataformas dividem um `paths.yaml`."""
    root = workspace_of(tmp_path)
    create_platform(root, SPEC)
    create_platform(root, ProjectSpec(name="other", board="de0-cv"))
    data = yaml.safe_load((root / "paths.yaml").read_text())
    assert len(data["provides"]) == 4


def test_a_component_is_not_listed_twice() -> None:
    """Um nome já listado é recusado, e uma seção ausente também."""
    text = new_paths("Project") + "tree: {}\n"
    once = register_paths(text, (NewComponent("a_map", ()),))
    assert "tree: {}" in once
    assert list(yaml.safe_load(once)["provides"]) == ["a_map"]
    with pytest.raises(FileExistsError):
        register_paths(once, (NewComponent("a_map", ()),))
    with pytest.raises(ValueError, match="provides"):
        register_paths("repository: x\n", ())


def test_an_existing_platform_is_not_overwritten(tmp_path: Path) -> None:
    """Uma segunda execução com o mesmo nome falha."""
    root = workspace_of(tmp_path)
    create_platform(root, SPEC)
    with pytest.raises(FileExistsError, match="demo-64k"):
        create_platform(root, SPEC)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"peripherals": ("lcd",)}, "offers"),
        ({"board": "other"}, "unknown board"),
    ],
)
def test_nothing_is_written_when_a_choice_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """O workspace fica como estava."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(**{**SPEC.__dict__, **change})
    with pytest.raises(ValueError, match=message):
        create_platform(root, spec)
    assert not (root / "src").exists()
    assert not (root / "paths.yaml").exists()


def test_a_failed_rendering_leaves_no_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pasta é removida quando o projeto de placa não sai."""
    root = workspace_of(tmp_path)

    def fail(request: GenerateRequest) -> Generated:
        raise ValueError(f"no pins for {request.board}")

    monkeypatch.setattr(build_module, "generate", fail)
    with pytest.raises(ValueError, match="no pins"):
        create_platform(root, SPEC)
    assert not (root / "src/cyclone-v/demo-64k").exists()
    assert not (root / "paths.yaml").exists()


def test_the_workspace_takes_the_modules_the_platform_records(
    tmp_path: Path,
) -> None:
    """Cada módulo fica no commit que a Platform registra."""
    shas = platform_source(tmp_path / "remote")
    target = tmp_path / "project" / "hardware"
    fetch_workspace(str(tmp_path / "remote/Platform"), target)
    for name, sha in shas.items():
        assert git(target / name, "rev-parse", "HEAD") == sha
        assert (target / name / name).is_file()
    status = git(target, "submodule", "status")
    assert len(status.splitlines()) == 1 + len(MODULES)
    assert "\n-" not in f"\n{status}"
    assert "path = Platform" in (target / ".gitmodules").read_text()
    for name in MODULES:
        assert not (target / "Platform" / name).exists()
    assert git(target / "Platform", "status", "--short") == ""
    with pytest.raises(FileExistsError):
        fetch_workspace(str(tmp_path / "remote/Platform"), target)


@pytest.mark.parametrize(
    "url", ["ext::sh -c id", "git://example.com/x.git", "../x"]
)
def test_a_module_address_that_is_not_https_is_refused(
    tmp_path: Path, url: str
) -> None:
    """Os endereços de um arquivo baixado não são confiáveis."""
    platform_source(tmp_path / "remote", url)
    with pytest.raises(ValueError, match="https"):
        fetch_workspace(
            str(tmp_path / "remote/Platform"), tmp_path / "hardware"
        )


def _run(
    monkeypatch: pytest.MonkeyPatch, root: Path, name: str, *extra: str
) -> None:
    """Roda `new-project --new NOME` num workspace, sem gerar."""
    argv = ["riscv-tools", "new-project", "--new", name]
    argv += ["--board", "de0-cv", "--repo", str(root), "--no-generate"]
    monkeypatch.setattr("sys.argv", [*argv, *extra])
    cli.main()


@pytest.mark.parametrize(
    "case",
    [
        ("pt", "Como mudar o projeto", "How to change"),
        ("en", "How to change the project", "Como mudar"),
    ],
)
def test_the_command_prints_the_help(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    case: tuple[str, str, str],
) -> None:
    """A ajuda diz os arquivos, no idioma pedido."""
    lang, heading, absent = case
    root = workspace_of(tmp_path / "hardware")
    _run(monkeypatch, root, NAME, "--profile", "rv32im", "--lang", lang)
    out = capsys.readouterr().out
    assert heading in out
    assert absent not in out
    assert "src/cyclone-v/demo-64k/platform.yaml" in out


def test_the_command_writes_the_manifest_and_the_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mostra-se o nome digitado. O slug nomeia todos os arquivos."""
    root = workspace_of(tmp_path / "hardware")
    _run(monkeypatch, root, "Meu Projeto Ação", "--profile", "rv32im")
    folder = root / "src/cyclone-v/meu-projeto-acao"
    text = (folder / "platform.yaml").read_text(encoding="utf-8")
    assert "# Platform Meu Projeto Ação (meu-projeto-acao)" in text
    data = yaml.safe_load((tmp_path / "project.yaml").read_text("utf-8"))
    assert data["name"] == "Meu Projeto Ação"
    assert data["slug"] == "meu-projeto-acao"
    assert data["repo"] == "hardware"
    assert data["platform"] == "src/cyclone-v/meu-projeto-acao"
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    assert "# Meu Projeto Ação" in readme
    assert (tmp_path / "rt").is_file()
    config = yaml.safe_load((folder / "config.yaml").read_text())
    assert config["quartus"]["project_name"] == "meu_projeto_acao_de0_cv"
    assert config["quartus"]["display_digits"] == 6


@pytest.mark.parametrize(
    "name", ["a/b", "x: y", "$(touch pwned)", "a\nb", "..", ""]
)
def test_a_dangerous_name_is_refused_before_anything_is_written(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    name: str,
) -> None:
    """O comando sai com status 1 e não cria nada."""
    root = workspace_of(tmp_path / "hardware")
    with pytest.raises(SystemExit) as stop:
        _run(monkeypatch, root, name)
    assert stop.value.code == 1
    assert "project name" in capsys.readouterr().err
    assert not (tmp_path / "project.yaml").exists()
    assert not (root / "src").exists()


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("demo-64k", "demo-64k"),
        ("Meu Projeto de Teste", "meu-projeto-de-teste"),
        ("MEU  projeto", "meu-projeto"),
        ("Projeto Ação_Final", "projeto-acao-final"),
        ("  Café -- da  manhã ", "cafe-da-manha"),
        ("a_b__c---d", "a-b-c-d"),
        ("Árvore 2", "arvore-2"),
    ],
)
def test_a_name_gives_a_slug(title: str, slug: str) -> None:
    """Caixa, acento, espaço, sublinhado e hífen são normalizados."""
    assert slugify(title) == slug
    assert check_title(title) == title.strip(" ")


@pytest.mark.parametrize(
    "title",
    [
        "",
        "   ",
        "a/b",
        "a\\b",
        "a.b",
        "..",
        "../x",
        'a"b',
        "a'b",
        "a\nb",
        "a\tb",
        "a\x00b",
        "$(rm -rf x)",
        "a; rm -rf /",
        "`id`",
        "a: b",
        "x\n- {name: y}",
        "a#b",
        "a{b}",
        "a&b",
    ],
)
def test_a_name_with_forbidden_characters_is_refused(title: str) -> None:
    """Vazio, só espaços e tudo fora do conjunto aceito."""
    with pytest.raises(ValueError, match="project name"):
        check_title(title)
    with pytest.raises(ValueError, match="project name"):
        slugify(title)


@pytest.mark.parametrize("title", ["1 teste", "123", "-9 x", "_9x", "日本"])
def test_a_name_whose_slug_does_not_start_with_a_letter(title: str) -> None:
    """O slug passa na mesma conferência que o nome passava."""
    with pytest.raises(ValueError, match="identifier"):
        slugify(title)


def test_an_existing_project_folder_is_refused_with_the_slug(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--dir` e um nome cuja pasta do slug existe falham, dizendo-a."""
    (tmp_path / "meu-projeto").mkdir()
    argv = ["riscv-tools", "new-project", "--new", "Meu  Projeto"]
    argv += ["--board", "de0-cv", "--dir", str(tmp_path)]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    assert stop.value.code == 1
    assert "'meu-projeto'" in capsys.readouterr().err


def test_the_positional_name_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O nome vem só de `--new`."""
    argv = ["riscv-tools", "new-project", "demo", "--board", "de0-cv"]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit):
        cli.main()


def test_a_simulation_has_no_board_and_names_the_sim_targets(
    tmp_path: Path,
) -> None:
    """As memórias ficam no núcleo e os periféricos são generics."""
    root = workspace_of(tmp_path)
    spec = ProjectSpec(
        name="sim",
        board="",
        target="simulation",
        peripherals=("switches", "clint", "plic", "timer"),
        data_bytes=32 * 1024,
    )
    created = create_platform(root, spec)
    assert created.folder == Path("src/simulation/sim")
    data = _platform(root, created.folder)
    assert data["target"] == "simulation"
    assert "boards" not in data
    assert data["memory"]["data"][0]["type"] == "onchip"
    assert data["memory"]["data"][0]["size"] == "32K"
    assert "instr_banks" not in data
    assert data["interrupts"]["clock_hz"] == 10000000
    assert "bank_specs" not in data["generate"]
    config = yaml.safe_load(
        (root / created.folder / "config.yaml").read_text()
    )
    assert config["extends"] == "../../../Platform/config/simulation.yaml"
    assert config["sim"]["targets"] == [
        "Project/sim_map",
        "Platform/modular_sim_top",
    ]
    assert sorted(config["sim"]["parameters"]) == [
        "HAS_SWITCHES",
        "HAS_TIMER",
        "HAS_UART_JTAG",
    ]
    boot = (root / created.folder / "runtime/boot_memory.S").read_text()
    assert "instr_banks.h" not in boot
    paths = yaml.safe_load((root / "paths.yaml").read_text())
    assert list(paths["provides"]) == ["sim_map"]
    assert (
        "src/simulation/sim/modular_map_pkg.vhd"
        in paths["provides"]["sim_map"]["sources"]
    )


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"console": "pins"}, "console jtag"),
        ({"icache_bits": 4096}, "without caches"),
        ({"peripherals": ("leds",)}, "the simulation"),
    ],
)
def test_what_a_simulation_does_not_have_is_refused(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    """Sem placa, console em pinos, caches ou periféricos de placa."""
    root = workspace_of(tmp_path)
    base: dict[str, Any] = {"name": "s", "board": "", "target": "simulation"}
    with pytest.raises(ValueError, match=message):
        create_platform(root, ProjectSpec(**{**base, **change}))


def test_the_sim_sources_follow_the_targets(tmp_path: Path) -> None:
    """`sim.targets` se resolve nos arquivos dos componentes."""
    root = workspace_of(tmp_path)
    assert sim_sources({"targets": ["Memory/boot_memory"]}, root) == [
        "Memory/boot_memory.vhd"
    ]
    assert sim_sources({"vhdl_sources": ["a.vhd"]}, root) == ["a.vhd"]


def test_the_specs_names_do_not_state_the_core(tmp_path: Path) -> None:
    """Os `.specs` do projeto novo se chamam `rv-fpga`, sem RV32."""
    root = workspace_of(tmp_path)
    created = create_platform(root, SPEC)
    data = _platform(root, created.folder)
    runtime = f"{created.folder.as_posix()}/runtime"
    specs = data["generate"]["specs"]["path"]
    assert specs == f"{runtime}/rv-fpga.specs"
    banks = [bank["path"] for bank in data["generate"]["bank_specs"]]
    assert banks == [
        f"{runtime}/rv-fpga-bank-a.specs",
        f"{runtime}/rv-fpga-bank-b.specs",
    ]
    config = yaml.safe_load(
        (root / created.folder / "config.yaml").read_text()
    )
    assert config["toolchain"]["specs"] == banks[0]


def test_the_board_project_is_generated_without_the_boot_image(
    tmp_path: Path,
) -> None:
    """O projeto novo ainda não tem a imagem da BOOT_MEMORY."""
    root = workspace_of(tmp_path)
    created = create_platform(root, SPEC)
    steps = dict(generation_steps(root, created, SPEC.board))
    assert ("--no-boot-image" in steps["Quartus project"]) is True
