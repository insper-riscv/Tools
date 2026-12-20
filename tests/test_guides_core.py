"""O comando `check-guides`: linguagens, saídas e relatórios."""

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in

from riscv_tools import guides
from riscv_tools.cli.parser import main
from riscv_tools.guides import config
from riscv_tools.guides.adapters import bash, dart
from riscv_tools.guides.files import guide_files
from riscv_tools.process import NO_LIMIT, QUICK, run_tool

FOOTER = "Copyright 2026 Insper. [Apache License](../LICENSE)"
# Um script que passa nas regras de estilo do guia de Bash.
SCRIPT = "#!/bin/bash\necho\n"
BASH_TOOLS = ["shellcheck", "shfmt", "bash-length", "bash-style"]


def _repository(root: Path, files: dict[str, str]) -> Path:
    """Cria um repositório git com alguns arquivos rastreados."""
    run_tool(["git", "init", "-q", str(root)], check=True, timeout=QUICK)
    for name, text in files.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)
    run_tool(["git", "-C", str(root), "add", "-A"], check=True, timeout=QUICK)
    return root


def _tool(folder: Path, name: str, body: str) -> None:
    """Escreve uma ferramenta falsa que a conferência acha no PATH."""
    path = folder / name
    path.write_text(f"#!/bin/sh\n{body}\n")
    path.chmod(0o755)


def _shfmt(folder: Path, body: str) -> None:
    """Escreve um `shfmt` falso que devolve uma árvore vazia no JSON."""
    tree = 'case "$*" in *--to-json*) echo "{}"; exit 0;; esac'
    _tool(folder, "shfmt", f"{tree}\n{body}")


@pytest.fixture(name="bin_dir")
def _bin_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Dá um PATH que só tem as ferramentas falsas do teste."""
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "git").symlink_to(str(shutil.which("git")))
    monkeypatch.setenv("PATH", str(folder))
    return folder


def test_a_folder_without_git_is_a_wrong_use(tmp_path: Path) -> None:
    """Sem `.git` o status é 2 e o motivo é dito."""
    report = guides.check_guides(tmp_path)
    check_equal(report.status, guides.EXIT_USAGE)
    check_in("not a git repository", report.problems[0])


def test_an_unknown_language_is_a_wrong_use(tmp_path: Path) -> None:
    """Um nome fora da lista de linguagens dá status 2."""
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    report = guides.check_guides(root, ["cobol"])
    check_equal(report.status, guides.EXIT_USAGE)
    check_in("cobol", report.problems[0])


def test_a_missing_tool_is_status_3_and_is_named(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Todo programa que falta é listado, e nada roda."""
    del bin_dir
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_MISSING_TOOL)
    check_in("shellcheck (needed by bash)", " ".join(report.problems))
    check_in("shfmt (needed by bash)", " ".join(report.problems))


def test_a_language_the_repository_lacks_needs_no_tool(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Um repositório sem Bash não precisa do `shellcheck`."""
    del bin_dir
    root = _repository(tmp_path / "r", {"notes.txt": "x\n"})
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_OK)


def test_violations_are_status_1_and_clean_is_status_0(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Ferramentas falsas decidem o resultado, lido pelos leitores."""
    _tool(
        bin_dir, "shellcheck", "echo 'a.sh:1:1: warning: x [SC2086]'; exit 1"
    )
    _shfmt(bin_dir, "exit 0")
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_VIOLATIONS)
    check_equal(
        [(v.tool, v.path, v.line, v.code) for v in report.violations],
        [("shellcheck", "a.sh", 1, "SC2086")],
    )
    _tool(bin_dir, "shellcheck", "exit 0")
    check_equal(guides.check_guides(root).status, guides.EXIT_OK)


def test_a_tool_that_fails_with_no_known_line_keeps_its_tail(
    tmp_path: Path, bin_dir: Path
) -> None:
    """A saída que nenhum leitor entende não se perde."""
    _tool(bin_dir, "shellcheck", "echo 'boom' >&2; exit 2")
    _shfmt(bin_dir, "exit 0")
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    report = guides.check_guides(root)
    check_equal(report.violations[0].code, "exit")
    check_equal(report.violations[0].message, "boom")


def test_a_script_longer_than_the_limit_is_reported(
    tmp_path: Path, bin_dir: Path
) -> None:
    """As linhas contam depois do `shfmt`, não no arquivo escrito."""
    _tool(bin_dir, "shellcheck", "exit 0")
    _shfmt(
        bin_dir,
        'case "$*" in *" -l "*) exit 0;; esac; i=0; '
        "while [ $i -lt 101 ]; do echo x; i=$((i+1)); done",
    )
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    found = guides.check_guides(root).violations
    check_equal([(v.tool, v.code) for v in found], [("bash-length", "length")])


def test_fix_runs_the_formatter_before_checking(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Com `fix`, o `shfmt -w` roda e depois a conferência."""
    log = tmp_path / "calls.txt"
    _tool(bin_dir, "shellcheck", "exit 0")
    _shfmt(bin_dir, f'echo "$*" >> {log}; exit 0')
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    guides.check_guides(root, fix=True)
    calls = log.read_text().splitlines()
    check_in("-w a.sh", calls[0])
    check_in("-l a.sh", calls[1])


def test_list_shows_the_tools_without_running_them(
    tmp_path: Path, bin_dir: Path
) -> None:
    """`--list` preenche as ferramentas e diz quais faltam."""
    del bin_dir
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    report = guides.check_guides(root, only_list=True)
    check_equal(report.tools, {"bash": BASH_TOOLS})
    check_in("missing shellcheck", " ".join(report.problems))
    check_equal(report.violations, [])


def test_markdown_runs_in_process_without_any_tool(
    tmp_path: Path, bin_dir: Path
) -> None:
    """A conferência de Markdown não precisa de programa da imagem."""
    del bin_dir
    root = _repository(tmp_path / "r", {"docs/a.md": "# T — x\n"})
    report = guides.check_guides(root, ["markdown"])
    check_equal(report.status, guides.EXIT_VIOLATIONS)
    check_in("no-em-dash", {v.code for v in report.violations})


def test_third_party_files_are_left_out(tmp_path: Path) -> None:
    """Código de terceiros e submódulos não são da organização."""
    root = _repository(
        tmp_path / "r",
        {
            "vendor/x.md": "# T — x\n",
            "sub/y.md": "# T — y\n",
            ".gitmodules": '[submodule "s"]\n\tpath = sub\n\turl = x\n',
        },
    )
    report = guides.check_guides(root, ["markdown"])
    check_equal(report.status, guides.EXIT_OK)


def test_a_local_copy_that_differs_from_the_guide_is_refused(
    tmp_path: Path,
) -> None:
    """Um `.clang-format` diferente da referência dá status 2."""
    root = _repository(
        tmp_path / "r",
        {".clang-format": "BasedOnStyle: LLVM\n", "a.c": "int x;\n"},
    )
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_USAGE)
    check_in(".clang-format differs", report.problems[0])


def test_a_local_copy_equal_to_the_guide_is_accepted(tmp_path: Path) -> None:
    """O mesmo arquivo da referência passa."""
    guide, _packaged = config.guides_folder()
    reference = guide / "referencias" / "c-cpp" / ".clang-format"
    root = _repository(
        tmp_path / "r",
        {".clang-format": reference.read_text(), "a.c": "int x;\n"},
    )
    report = guides.check_guides(root, only_list=True)
    check_equal(report.status, guides.EXIT_OK)


def test_a_rule_set_in_pyproject_is_refused(tmp_path: Path) -> None:
    """`select` em `[tool.ruff.lint]` cria um conjunto de regras."""
    text = (
        "[tool.ruff]\nexclude = ['x']\n[tool.ruff.lint]\nselect = ['E']\n"
        "per-file-ignores = {}\n"
    )
    root = _repository(
        tmp_path / "r", {"pyproject.toml": text, "a.py": "x = 1\n"}
    )
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_USAGE)
    check_equal(
        report.problems, ["pyproject.toml [tool.ruff.lint] sets select"]
    )


def test_the_environment_chooses_the_folder_of_the_guides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`ORG_GUIDES_DIR` vale mais; sem ela, a cópia do pacote."""
    (tmp_path / "referencias").mkdir()
    monkeypatch.setenv(config.ENVIRONMENT, str(tmp_path))
    check_equal(config.guides_folder(), (tmp_path, False))
    monkeypatch.setenv(config.ENVIRONMENT, str(tmp_path / "none"))
    check_equal(config.guides_folder(), (config.PACKAGED, True))


def test_shfmt_options_come_from_the_editorconfig() -> None:
    """O `.editorconfig` de referência dá `-i 2 -ln bash -ci -bn`."""
    guide, _packaged = config.guides_folder()
    flags = bash.shfmt_flags(guide / "referencias" / "bash" / ".editorconfig")
    check_equal(flags, ["-i", "2", "-ln", "bash", "-ci", "-bn"])


def test_the_command_prints_json_and_exits_with_the_status(
    tmp_path: Path,
    bin_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`check-guides --format json` escreve o relatório e sai com 1."""
    del bin_dir
    monkeypatch.setenv(config.ENVIRONMENT, str(tmp_path / "none"))
    root = _repository(tmp_path / "r", {"docs/a.md": "# T — x\n"})
    words = ["check-guides", "--lang", "markdown", "--format", "json"]
    monkeypatch.setattr(sys, "argv", ["riscv-tools", f"--root={root}", *words])
    with pytest.raises(SystemExit) as stop:
        main()
    check_equal(stop.value.code, guides.EXIT_VIOLATIONS)
    data = json.loads(capsys.readouterr().err)
    check_equal(data["status"], 1)
    check_in("markdown/markdown-style", data["summary"])
    check(data["packaged"])


def test_a_git_that_cannot_list_is_a_wrong_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Um repositório que o git recusa é status 2, não um sucesso."""
    root = _repository(tmp_path / "r", {"a.md": "# T\n"})
    (tmp_path / "bin").mkdir()
    refuse = tmp_path / "bin" / "git"
    refuse.write_text("#!/bin/sh\necho 'dubious ownership' >&2\nexit 128\n")
    refuse.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    report = guides.check_guides(root, ["markdown"])
    check_equal(report.status, guides.EXIT_USAGE)
    check_in("dubious ownership", report.problems[0])


def test_a_repository_with_no_tracked_file_is_a_wrong_use(
    tmp_path: Path,
) -> None:
    """Não haver o que conferir é dito, não contado como sucesso."""
    root = _repository(tmp_path / "r", {})
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_USAGE)
    check_in("tracks no file", report.problems[0])


def test_the_ci_folder_is_covered_and_other_hidden_ones_are_not(
    tmp_path: Path,
) -> None:
    """Os scripts de `.github` seguem os guias; `.venv` e afins, não."""
    root = _repository(
        tmp_path / "r",
        {
            ".github/scripts/ci.sh": "true\n",
            ".github/actions/plan/plan.sh": "true\n",
            ".github/vendor/x.sh": "true\n",
            ".venv/lib/x.sh": "true\n",
            "scripts/run.sh": "true\n",
        },
    )
    found = guide_files(root)
    check_equal(
        found["bash"],
        [
            ".github/actions/plan/plan.sh",
            ".github/scripts/ci.sh",
            "scripts/run.sh",
        ],
    )


def test_clippy_runs_with_the_reference_folder(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Toda ferramenta de Rust roda, e o clippy recebe o diretório."""
    seen = tmp_path / "dir.txt"
    _tool(
        bin_dir,
        "cargo",
        f'if [ "$1" = clippy ]; then echo "$CLIPPY_CONF_DIR" > {seen}; fi',
    )
    for name in ("cargo-audit", "cargo-deny"):
        _tool(bin_dir, name, "exit 0")
    root = _repository(
        tmp_path / "r", {"a.rs": "fn main() {}\n", "Cargo.toml": ""}
    )
    report = guides.check_guides(root, ["rust"])
    check_equal(report.status, guides.EXIT_OK)
    check_in("referencias/rust", seen.read_text())


def test_the_list_in_json_is_only_json(
    tmp_path: Path,
    bin_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`--list --format json` leva as ferramentas dentro do objeto."""
    _tool(bin_dir, "shellcheck", "exit 0")
    _shfmt(bin_dir, "exit 0")
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    words = ["check-guides", "--list", "--format", "json"]
    monkeypatch.setattr(sys, "argv", ["riscv-tools", f"--root={root}", *words])
    with pytest.raises(SystemExit):
        main()
    data = json.loads(capsys.readouterr().out)
    check_equal(data["tools"], {"bash": BASH_TOOLS})


def test_vhdl_violations_are_told_one_by_one(tmp_path: Path) -> None:
    """Violações têm arquivo, linha e regra; os excluídos, nenhuma."""
    text = "library ieee;\nENTITY foo IS\nEND;\n"
    root = _repository(
        tmp_path / "r",
        {
            "src/a.vhd": text,
            "src/gen/b.vhd": text,
            "paths.yaml": "tree:\n  guides:\n    exclude: ['src/gen/*']\n",
        },
    )
    found = guides.check_guides(root, ["vhdl"]).violations
    check_equal({v.path for v in found}, {"src/a.vhd"})
    check(all(v.line > 0 and v.code != "exit" for v in found))


@pytest.mark.parametrize(
    "name",
    [
        ".pylintrc",
        ".rustfmt.toml",
        ".clippy.toml",
        "pylint.toml",
        "pycodestyle.cfg",
        "markdown.yaml",
    ],
)
def test_every_local_copy_that_differs_is_refused(
    tmp_path: Path, name: str
) -> None:
    """Uma configuração local diferente da referência dá status 2."""
    sources = {
        ".pylintrc": "a.py",
        "pylint.toml": "a.py",
        "pycodestyle.cfg": "a.py",
        ".rustfmt.toml": "a.rs",
        ".clippy.toml": "a.rs",
        "markdown.yaml": "a.md",
    }
    root = _repository(
        tmp_path / "r", {name: "own = 1\n", sources[name]: "x\n"}
    )
    report = guides.check_guides(root)
    check_equal(report.status, guides.EXIT_USAGE)
    check_in(f"{name} differs", report.problems[0])


def test_a_listing_of_shfmt_counts_even_with_status_0(
    tmp_path: Path, bin_dir: Path
) -> None:
    """Um `shfmt` antigo lista o arquivo mal formatado e sai com 0."""
    _tool(bin_dir, "shellcheck", "exit 0")
    _shfmt(bin_dir, 'case "$*" in *" -l "*) echo a.sh;; esac')
    root = _repository(tmp_path / "r", {"a.sh": SCRIPT})
    found = guides.check_guides(root).violations
    check_equal([(v.tool, v.path) for v in found], [("shfmt", "a.sh")])


def test_dart_tools_run_without_a_time_limit(
    tmp_path: Path, bin_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O `dart analyze` de um pacote grande não é cortado aos 2 min."""
    limits: list[float | None] = []

    def record(cmd: list[str], **options: Any) -> Any:
        limits.append(options["timeout"])
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(dart, "run_tool", record)
    _tool(bin_dir, "dart", "exit 0")
    root = _repository(tmp_path / "r", {"pubspec.yaml": "name: a\n"})
    check_equal(guides.check_guides(root, ["dart"]).status, guides.EXIT_OK)
    check_equal(limits, [NO_LIMIT])


def test_a_vhdl_file_outside_the_sources_is_checked(tmp_path: Path) -> None:
    """Só as exclusões do `paths.yaml` deixam um `.vhd` de fora."""
    text = "library ieee;\nENTITY foo IS\nEND;\n"
    root = _repository(
        tmp_path / "r",
        {
            "rtl/a.vhd": text,
            "rtl/ip.vhd": text,
            "paths.yaml": "tree:\n  vhdl_style:\n    exclude: [rtl/ip.vhd]\n",
        },
    )
    found = guides.check_guides(root, ["vhdl"]).violations
    check_equal({v.path for v in found}, {"rtl/a.vhd"})


def test_the_vsg_reads_the_configuration_of_the_guides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`ORG_GUIDES_DIR` dá o `vsg.yaml`, e a cópia tem de ser igual."""
    folder = tmp_path / "guides" / "referencias" / "vhdl"
    folder.mkdir(parents=True)
    (folder / "vsg.yaml").write_text(
        "rule:\n  global: {}\n  port_600:\n    prefixes: [zz_]\n"
    )
    monkeypatch.setenv("ORG_GUIDES_DIR", str(tmp_path / "guides"))
    text = "entity foo is\n  port (i_a : in bit);\nend entity;\n"
    root = _repository(tmp_path / "r", {"src/a.vhd": text})
    seen = guides.check_guides(root, ["vhdl"]).violations
    check(any("zz_" in v.message for v in seen))
    other = _repository(
        tmp_path / "o", {"src/a.vhd": text, "vsg.yaml": "rule: {}\n"}
    )
    report = guides.check_guides(other, ["vhdl"])
    check_equal(report.status, guides.EXIT_USAGE)
    check_in("vsg.yaml differs", report.problems[0])


@pytest.mark.parametrize(
    ("manifest", "problem"),
    [
        ("[tool.ruff\n", "not valid TOML"),
        ("[tool.deptry]\nignore = ['DEP001']\n", "sets ignore"),
    ],
)
def test_a_manifest_that_cannot_be_accepted_is_a_wrong_use(
    tmp_path: Path, manifest: str, problem: str
) -> None:
    """Um `pyproject.toml` quebrado ou que cria regra dá status 2."""
    root = _repository(
        tmp_path / "r", {"a.py": "x = 1\n", "pyproject.toml": manifest}
    )
    report = guides.check_guides(root, ["python"])
    check_equal(report.status, guides.EXIT_USAGE)
    check_in(problem, report.problems[0])


def test_arguments_for_a_check_without_a_command_are_refused(
    tmp_path: Path,
) -> None:
    """Seriam ignorados em silêncio, então a execução não começa."""
    root = _repository(
        tmp_path / "r",
        {
            "a.md": "# A\n",
            "paths.yaml": "tree:\n  guides:\n    arguments:\n"
            "      markdown-style: [--x]\n",
        },
    )
    report = guides.check_guides(root, ["markdown"])
    check_equal(report.status, guides.EXIT_USAGE)
