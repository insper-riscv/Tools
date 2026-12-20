"""Testes do tree_check."""

import argparse
from pathlib import Path

import pytest
from support import (
    check,
    check_equal,
    check_false,
    check_in,
    check_not_in,
    run_check_tree_main,
)

from riscv_tools.cli.tree_cmd import cmd_check_tree
from riscv_tools.tree_check import (
    FORMAL_FILES,
    KINDS,
    STANDARD_FILES,
    VHDL_FILES,
    check_tree,
    rule_names,
)

GITMODULES = """[submodule "Common-Components"]
\tpath = src/common
\turl = https://github.com/insper-riscv/Common-Components.git
"""


def _write(path: Path, text: str = "") -> None:
    """Cria um arquivo e as pastas acima dele."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def _conforming(root: Path) -> None:
    """Monta um repositório Core que cumpre todas as regras."""
    folders = {".github/workflows", "src", "tests/python/unittests"}
    for name in (*STANDARD_FILES, *VHDL_FILES, *FORMAL_FILES):
        if name in folders:
            (root / name).mkdir(parents=True, exist_ok=True)
        else:
            _write(root / name)
    for name in (
        "src/core/core.vhd",
        "src/I/alu.vhd",
        "tests/vhdl/alu_tb.vhd",
        "docs/pt-br/pipeline/README.md",
        "docs/en/pipeline/README.md",
    ):
        _write(root / name)
    _write(root / ".gitmodules", GITMODULES)
    _write(
        root / "paths.yaml",
        "tree:\n  identifier_folders: [I]\n"
        "provides:\n  alu:\n    sources: [src/I/alu.vhd]\n"
        "  core:\n    sources: [src/core/core.vhd]\n    requires: [alu]\n",
    )


def test_a_conforming_tree_has_no_problem(tmp_path: Path) -> None:
    """Um repositório que cumpre todas as regras passa."""
    _conforming(tmp_path)
    check_false(check_tree(tmp_path, "core"))


def test_standard_files_reports_each_missing_file(tmp_path: Path) -> None:
    """Um arquivo padrão ausente é relatado pelo nome."""
    _conforming(tmp_path)
    (tmp_path / "CITATION.cff").unlink()
    (tmp_path / "formal" / "run.py").unlink()
    problems = check_tree(tmp_path, "core", ["standard-files"])
    check_equal(
        problems,
        [
            "standard-files missing CITATION.cff",
            "standard-files missing formal/run.py",
        ],
    )


def test_common_components_needs_no_formal_folder(tmp_path: Path) -> None:
    """O tipo sem provas não é cobrado de `formal/run.py`."""
    _conforming(tmp_path)
    (tmp_path / "formal" / "run.py").unlink()
    check_false(check_tree(tmp_path, "common-components"))


def test_the_shell_runner_still_counts_during_the_move(tmp_path: Path) -> None:
    """Um repositório que ainda tem `formal/run.sh` passa."""
    _conforming(tmp_path)
    (tmp_path / "formal" / "run.py").unlink()
    _write(tmp_path / "formal" / "run.sh")
    check_false(check_tree(tmp_path, "core"))


def test_a_formal_kind_without_any_runner_is_reported(tmp_path: Path) -> None:
    """Sem `run.py` e `run.sh`, o problema cita `run.py`."""
    _conforming(tmp_path)
    (tmp_path / "formal" / "run.py").unlink()
    check_equal(
        check_tree(tmp_path, "core", ["standard-files"]),
        ["standard-files missing formal/run.py"],
    )


def test_language_pairs_reports_a_missing_half(tmp_path: Path) -> None:
    """Um README sem a metade em inglês é relatado."""
    _conforming(tmp_path)
    (tmp_path / "README.en.md").unlink()
    problems = check_tree(tmp_path, "core", ["language-pairs"])
    check_equal(
        problems,
        ["language-pairs missing README.en.md, the pair of its other half"],
    )


def test_language_pairs_reports_a_document_without_its_mirror(
    tmp_path: Path,
) -> None:
    """Um documento tem o mesmo caminho no outro idioma."""
    _conforming(tmp_path)
    _write(tmp_path / "docs" / "pt-br" / "ISA" / "I" / "alu.md")
    _write(tmp_path / "docs" / "en" / "pipeline" / "extra.md")
    problems = check_tree(tmp_path, "core", ["language-pairs"])
    check_equal(
        problems,
        [
            "language-pairs missing docs/en/ISA/I/alu.md, mirror of pt-br",
            "language-pairs missing docs/pt-br/pipeline/extra.md,"
            " mirror of en",
        ],
    )


def test_vhdl_location_reports_a_file_outside_src(tmp_path: Path) -> None:
    """Um `.vhd` fora de `src/` e `tests/vhdl/` falha."""
    _conforming(tmp_path)
    _write(tmp_path / "common" / "adder.vhd")
    _write(tmp_path / "top.vhd")
    problems = check_tree(tmp_path, "core", ["vhdl-location"])
    check_equal(
        problems,
        [
            "vhdl-location top.vhd is outside src/, base/src/ and tests/vhdl/",
            "vhdl-location common/adder.vhd is outside src/, base/src/"
            " and tests/vhdl/",
        ],
    )


def test_vhdl_location_accepts_the_shared_base_folder(
    tmp_path: Path,
) -> None:
    """Um `.vhd` em `base/src/` está numa pasta feita para ele."""
    _conforming(tmp_path)
    _write(tmp_path / "base" / "src" / "soc" / "soc.vhd")
    check_equal(check_tree(tmp_path, "core", ["vhdl-location"]), [])


def test_vhdl_location_leaves_out_build_output_and_submodules(
    tmp_path: Path,
) -> None:
    """Saídas de build e pastas de submódulo não são conferidas."""
    _conforming(tmp_path)
    _write(tmp_path / "build" / "work" / "gen.vhd")
    _write(tmp_path / "other" / "x.vhd")
    _write(tmp_path / "other" / ".git")
    check_false(check_tree(tmp_path, "core", ["vhdl-location"]))


def test_common_submodule_requires_the_mount_at_src_common(
    tmp_path: Path,
) -> None:
    """O Common-Components tem de ser declarado em `src/common`."""
    _conforming(tmp_path)
    (tmp_path / ".gitmodules").write_text(
        GITMODULES.replace("src/common", "Common-Components")
    )
    problems = check_tree(tmp_path, "core", ["common-submodule"])
    check_equal(
        problems,
        ["common-submodule src/common is not declared in .gitmodules"],
    )


def test_common_submodule_requires_the_right_repository(
    tmp_path: Path,
) -> None:
    """O submódulo em `src/common` tem de ser o Common-Components."""
    _conforming(tmp_path)
    (tmp_path / ".gitmodules").write_text(
        GITMODULES.replace("Common-Components.git", "Memory.git")
    )
    problems = check_tree(tmp_path, "core", ["common-submodule"])
    check_equal(len(problems), 1)
    check_in("not Common-Components", problems[0])


def test_common_submodule_is_reported_without_gitmodules(
    tmp_path: Path,
) -> None:
    """Um repositório sem `.gitmodules` não o monta."""
    _conforming(tmp_path)
    (tmp_path / ".gitmodules").unlink()
    check_equal(
        check_tree(tmp_path, "core", ["common-submodule"]),
        ["common-submodule src/common is not declared in .gitmodules"],
    )


def test_folder_names_reject_space_accent_and_capitals(
    tmp_path: Path,
) -> None:
    """Pasta que um build quebraria ou deformaria é relatada."""
    _conforming(tmp_path)
    (tmp_path / "docs" / "pt-br" / "meu doc").mkdir()
    (tmp_path / "docs" / "pt-br" / "memória").mkdir()
    (tmp_path / "src" / "Cache").mkdir()
    problems = check_tree(tmp_path, "core", ["folder-names"])
    check_equal(
        [line.split(":")[0] for line in problems],
        [
            "folder-names docs/pt-br/memória",
            "folder-names docs/pt-br/meu doc",
            "folder-names src/Cache",
        ],
    )


def test_folder_names_accept_the_identifiers_listed_in_paths_yaml(
    tmp_path: Path,
) -> None:
    """Identificadores citados no `paths.yaml` mantêm as maiúsculas."""
    _conforming(tmp_path)
    (tmp_path / "src" / "Zicsr").mkdir()
    problems = check_tree(tmp_path, "core", ["folder-names"])
    check_equal(
        problems,
        [
            "folder-names src/Zicsr: use lowercase letters, digits,"
            " hyphens, underscores and dots, with no space or accent"
        ],
    )
    (tmp_path / "paths.yaml").write_text(
        "tree:\n  identifier_folders: [I, Zicsr]\n"
    )
    check_false(check_tree(tmp_path, "core", ["folder-names"]))


def test_folder_names_leave_out_vendor_code(tmp_path: Path) -> None:
    """Código de terceiros mantém os nomes com que veio."""
    _conforming(tmp_path)
    (tmp_path / "src" / "vendor" / "OpenCores_Uart").mkdir(parents=True)
    check_false(check_tree(tmp_path, "core", ["folder-names"]))


def test_rules_depend_on_the_kind() -> None:
    """As regras de layout de VHDL não valem nos outros tipos."""
    check_equal(
        rule_names("tools"),
        ["standard-files", "language-pairs", "provides-required"],
    )
    check_equal(
        rule_names("core"),
        [
            "standard-files",
            "language-pairs",
            "vhdl-location",
            "common-submodule",
            "folder-names",
            "entity-coverage",
            "manifest",
            "provides-required",
        ],
    )
    check_not_in("common-submodule", rule_names("common-components"))
    check(set(KINDS) >= {"top", "tests", "certification", "infra"})


def test_an_unknown_kind_or_rule_is_an_error(tmp_path: Path) -> None:
    """Tipo ou regra que não existe ou não se aplica falha."""
    with pytest.raises(ValueError, match="unknown kind"):
        check_tree(tmp_path, "nothing")
    with pytest.raises(ValueError, match="does not apply to tools"):
        check_tree(tmp_path, "tools", ["vhdl-location"])


def test_cmd_check_tree_exit_status(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """O comando imprime OK ou sai com 1 listando os problemas."""
    _conforming(tmp_path)
    args = argparse.Namespace(
        kind="core", only=None, root=str(tmp_path), config=None
    )
    cmd_check_tree(args)
    check_in("tree OK: core", capsys.readouterr().out)
    (tmp_path / "LICENSE").unlink()
    with pytest.raises(SystemExit) as failed:
        cmd_check_tree(args)
    check_equal(failed.value.code, 1)
    check_in("TREE standard-files missing LICENSE", capsys.readouterr().err)
    bad = argparse.Namespace(
        kind="core", only="nothing", root=str(tmp_path), config=None
    )
    with pytest.raises(SystemExit) as unknown:
        cmd_check_tree(bad)
    check_equal(unknown.value.code, 2)


def test_the_subcommand_is_registered_without_a_config(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`riscv-tools check-tree` roda sem `--config`."""
    _conforming(tmp_path)
    run_check_tree_main(
        monkeypatch, tmp_path, "core", "standard-files,language-pairs"
    )
    check_in("rules standard-files, language-pairs", capsys.readouterr().out)


def test_language_pairs_ignores_en_twins_inside_a_language_folder(
    tmp_path: Path,
) -> None:
    """Um `README.en.md` em `docs/<lang>/` dispensa espelho."""
    _conforming(tmp_path)
    _write(tmp_path / "docs" / "pt-br" / "boards" / "README.md")
    _write(tmp_path / "docs" / "pt-br" / "boards" / "README.en.md")
    _write(tmp_path / "docs" / "en" / "boards" / "README.md")
    problems = check_tree(tmp_path, "core", ["language-pairs"])
    check_equal(problems, [])


def test_folder_names_say_what_is_accepted(tmp_path: Path) -> None:
    """A mensagem cita o sublinhado e o ponto que aceita."""
    _conforming(tmp_path)
    (tmp_path / "src" / "a_b.c").mkdir()
    (tmp_path / "src" / "A").mkdir()
    problems = check_tree(tmp_path, "core", ["folder-names"])
    check_equal(len(problems), 1)
    check_in("underscores and dots", problems[0])
