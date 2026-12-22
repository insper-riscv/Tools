"""Testes da regra `provides-required` do `check-tree`."""

from pathlib import Path

from riscv_tools.tree_check import KINDS, check_tree

COMPONENT = "provides:\n  a:\n    sources: [src/a.vhd]\n"


def _repository(root: Path, paths: str) -> None:
    """Monta um fonte e um `paths.yaml`."""
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "a.vhd").write_text("")
    (root / "paths.yaml").write_text(paths)


def _required(root: Path, kind: str) -> list[str]:
    """Roda só a regra `provides-required`."""
    return check_tree(root, kind, ["provides-required"])


def test_a_vhdl_repository_without_provides_fails(tmp_path: Path) -> None:
    """Perder a seção reprova todo tipo VHDL."""
    _repository(tmp_path, "tree:\n  identifier_folders: []\n")
    for kind in ("common-components", "core", "memory", "peripherals", "top"):
        problems = _required(tmp_path, kind)
        assert len(problems) == 1
        assert "provides-required paths.yaml declares no" in problems[0]


def test_a_missing_paths_yaml_fails_too(tmp_path: Path) -> None:
    """Sem o arquivo também não há seção."""
    assert len(_required(tmp_path, "core")) == 1


def test_a_repository_with_provides_passes(tmp_path: Path) -> None:
    """Declarar a seção atende a regra."""
    _repository(tmp_path, COMPONENT)
    for kind in KINDS:
        assert not _required(tmp_path, kind)


def test_a_malformed_section_is_left_to_the_manifest_rule(
    tmp_path: Path,
) -> None:
    """Uma seção que existe não é relatada como ausente."""
    _repository(tmp_path, "provides:\n  a: {}\n")
    assert not _required(tmp_path, "core")
    assert "manifest" in check_tree(tmp_path, "core", ["manifest"])[0]


def test_the_tree_section_can_opt_out(tmp_path: Path) -> None:
    """`require_provides: false` deixa um repo VHDL sem a seção."""
    _repository(tmp_path, "tree:\n  require_provides: false\n")
    assert not _required(tmp_path, "memory")


def test_the_tree_section_can_ask_for_other_kinds(tmp_path: Path) -> None:
    """Os outros tipos são isentos, salvo `require_provides: true`."""
    _repository(tmp_path, "tree:\n  identifier_folders: []\n")
    assert not _required(tmp_path, "tools")
    _repository(tmp_path, "tree:\n  require_provides: true\n")
    assert len(_required(tmp_path, "tools")) == 1


def test_a_value_that_is_not_a_boolean_is_reported(tmp_path: Path) -> None:
    """Só true ou false é aceito."""
    _repository(tmp_path, "tree:\n  require_provides: yes please\n")
    assert _required(tmp_path, "core") == [
        "provides-required tree.require_provides is true or false"
    ]


def test_the_default_run_includes_the_rule(tmp_path: Path) -> None:
    """Um `check-tree` sem `--only` pega a perda."""
    _repository(tmp_path, "tree:\n  identifier_folders: []\n")
    problems = check_tree(tmp_path, "memory")
    assert "provides-required" in " ".join(
        problem.split()[0] for problem in problems
    )
