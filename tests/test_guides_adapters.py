"""As linhas de comando que o adaptador de cada linguagem monta."""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from support import check, check_equal, check_in, check_not_in

from riscv_tools.guides import config
from riscv_tools.guides.adapters import ADAPTERS, dart
from riscv_tools.guides.model import Context, ToolSpec

PYPROJECT = """\
[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "D"]

[tool.pyright]
extraPaths = ["src"]
venv = ".venv"
"""


def _context(
    root: Path, scratch: Path, files: dict[str, list[str]]
) -> Context:
    """Dá um contexto sobre a cópia dos guias que o pacote traz."""
    scratch.mkdir(exist_ok=True)
    return Context(root, config.PACKAGED, files, scratch)


def _by_name(specs: list[ToolSpec]) -> dict[str, ToolSpec]:
    """Indexa os specs pelo nome da ferramenta."""
    return {spec.name: spec for spec in specs}


def test_python_tools_read_the_reference_and_the_local_additions(
    tmp_path: Path,
) -> None:
    """O ruff recebe referência e ignores; o pyright, um arquivo."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text(PYPROJECT)
    context = _context(root, tmp_path / "scratch", {"python": ["src/a.py"]})
    tools = _by_name(ADAPTERS["python"](context))
    ruff = tools["ruff"].command
    check_in("--force-exclude", ruff)
    check_in(
        'lint.per-file-ignores={"tests/**" = ["S101", "D"]}',
        ruff,
    )
    written = json.loads((context.scratch / "pyrightconfig.json").read_text())
    check_equal(written["typeCheckingMode"], "strict")
    check_equal(written["include"], ["../repo/src/a.py"])
    check_equal(written["extraPaths"], [str(root / "src")])
    check_equal(written["venv"], ".venv")
    check_in("strict", (context.scratch / "pyrefly.toml").read_text())


def test_python_tools_that_need_a_file_are_left_out_without_it(
    tmp_path: Path,
) -> None:
    """`deptry`, `codeclone` e `uv audit` exigem o arquivo que leem."""
    root = tmp_path / "repo"
    root.mkdir()
    context = _context(root, tmp_path / "scratch", {"python": ["a.py"]})
    names = [spec.name for spec in ADAPTERS["python"](context)]
    for absent in ("deptry", "codeclone", "uv-audit"):
        check_not_in(absent, names)
    (root / "uv.lock").write_text("")
    (root / "pyproject.toml").write_text("[project]\n")
    names = [spec.name for spec in ADAPTERS["python"](context)]
    check_in("deptry", names)
    check_in("uv-audit", names)


def test_network_tools_are_marked(tmp_path: Path) -> None:
    """`semgrep` e `uv audit` falham sem rede, então dizem isso."""
    (tmp_path / "uv.lock").write_text("")
    context = _context(tmp_path, tmp_path / "s", {"python": ["a.py"]})
    tools = _by_name(ADAPTERS["python"](context))
    check_equal(tools["semgrep"].network, True)
    check_equal(tools["uv-audit"].network, True)
    check_equal(tools["ruff"].network, False)


def test_c_tools_use_the_standards_of_the_guides(tmp_path: Path) -> None:
    """C é conferido como gnu23 e C++ como gnu++23, cada um à parte."""
    files = {"c-cpp": ["a.c", "a.h", "b.cpp"]}
    context = _context(tmp_path, tmp_path / "s", files)
    tools = _by_name(ADAPTERS["c-cpp"](context))
    check_equal(tools["clang-tidy"].command[-1], "-std=gnu23")
    check_in("a.c", tools["clang-tidy"].command)
    check_not_in("a.h", tools["clang-tidy"].command)
    check_equal(tools["clang-tidy-cpp"].command[-1], "-std=gnu++23")
    check_in("--Werror", tools["clang-format"].command)
    check_in("-i", tools["clang-format"].fix or [])


def test_each_formatter_has_a_fix_and_each_reader_does_not(
    tmp_path: Path,
) -> None:
    """Só os formatadores podem reescrever arquivos."""
    (tmp_path / "Cargo.toml").write_text("")
    files = {
        "python": ["a.py"],
        "bash": ["a.sh"],
        "rust": ["a.rs"],
        "dart": ["lib/a.dart", "pubspec.yaml"],
    }
    context = _context(tmp_path, tmp_path / "s", files)
    fixable = {
        spec.name
        for language in files
        for spec in ADAPTERS[language](context)
        if spec.fix
    }
    check_equal(fixable, {"ruff-format", "shfmt", "cargo-fmt", "dart-format"})


def test_dockerfile_uses_the_reference_configuration(
    tmp_path: Path,
) -> None:
    """O hadolint recebe a configuração do guia."""
    context = _context(
        tmp_path, tmp_path / "s", {"dockerfile": ["Dockerfile"]}
    )
    (spec,) = ADAPTERS["dockerfile"](context)
    check_in("--config", spec.command)
    check_equal(spec.command[-1], "Dockerfile")


def test_rust_clippy_reads_the_reference_folder(tmp_path: Path) -> None:
    """O clippy acha a pasta da referência por uma variável."""
    (tmp_path / "Cargo.toml").write_text("")
    context = _context(tmp_path, tmp_path / "s", {"rust": ["src/main.rs"]})
    tools = _by_name(ADAPTERS["rust"](context))
    clippy = tools["cargo-clippy"]
    check_equal(clippy.binary, "cargo")
    check_equal(clippy.command[:2], ["cargo", "clippy"])
    check_equal(
        clippy.env["CLIPPY_CONF_DIR"],
        str(config.PACKAGED / "referencias" / "rust"),
    )
    check_in("-D", clippy.command)
    check_equal(tools["cargo-audit"].network, True)


def test_pylint_skips_the_ignored_folders_and_gets_the_source_roots(
    tmp_path: Path,
) -> None:
    """O pylint usa o `ignore` e o `source-roots` do pyproject."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text(
        '[tool.pylint.main]\nignore = ["stubs"]\n'
        'source-roots = ["src", "tests"]\n'
    )
    files = ["src/a.py", "stubs/b.py", "tests/c.py"]
    context = _context(root, tmp_path / "scratch", {"python": files})
    command = _by_name(ADAPTERS["python"](context))["pylint"].command
    check_in("src/a.py", command)
    check_in("tests/c.py", command)
    check_not_in("stubs/b.py", command)
    check_in(f"--source-roots={root / 'src'},{root / 'tests'}", command)


def test_pyrefly_gets_the_python_of_the_repository_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O pyrefly roda numa pasta temporária, então recebe o `.venv`."""
    monkeypatch.delenv("UV_PROJECT_ENVIRONMENT", raising=False)
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    root = tmp_path / "repo"
    (root / ".venv" / "bin").mkdir(parents=True)
    python = root / ".venv" / "bin" / "python"
    python.write_text("")
    context = _context(root, tmp_path / "scratch", {"python": ["a.py"]})
    ADAPTERS["python"](context)
    written = (context.scratch / "pyrefly.toml").read_text()
    check_in(f'python-interpreter-path = "{python}"', written)


def test_pyrefly_skips_the_files_its_exclusions_name(tmp_path: Path) -> None:
    """O pyrefly confere o que recebe, então as exclusões valem aqui."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text(
        '[tool.pyrefly]\nproject-excludes = ["scripts/**", "**/gen_*.py"]\n'
    )
    files = ["src/a.py", "scripts/s.py", "src/gen_x.py", "tests/t.py"]
    context = _context(root, tmp_path / "scratch", {"python": files})
    command = _by_name(ADAPTERS["python"](context))["pyrefly"].command
    check_in("src/a.py", command)
    check_in("tests/t.py", command)
    check_not_in("scripts/s.py", command)
    check_not_in("src/gen_x.py", command)


def test_python_tools_receive_the_paths_of_the_repository(
    tmp_path: Path,
) -> None:
    """Cada chave aceita do `pyproject.toml` chega à sua ferramenta."""
    root = tmp_path / "repo"
    root.mkdir()
    (root / "pyproject.toml").write_text(PATHS_PYPROJECT)
    files = ["src/a.py", "src/gen/g.py", "tests/t.py", "tools/x.py"]
    context = _context(root, tmp_path / "scratch", {"python": files})
    tools = _by_name(ADAPTERS["python"](context))
    check_in(f'src=["{root / "lib"}"]', tools["ruff"].command)
    check_in('format.exclude=["gen/**"]', tools["ruff-format"].command)
    pyrefly = [w for w in tools["pyrefly"].command if w in files]
    check_equal(pyrefly, ["src/a.py", "src/gen/g.py", "tests/t.py"])
    complexipy = [w for w in tools["complexipy"].command if w in files]
    check_equal(complexipy, ["src/a.py"])


def test_python_tools_with_no_file_left_do_not_run(tmp_path: Path) -> None:
    """Uma lista vazia faria a ferramenta conferir outra coisa."""
    (tmp_path / "pyproject.toml").write_text(
        """[tool.pylint.main]
ignore = ["x"]
[tool.pyrefly]
project-excludes = ["x/**"]
[tool.complexipy]
exclude = ["x"]
"""
    )
    context = _context(tmp_path, tmp_path / "s", {"python": ["x/a.py"]})
    names = [spec.name for spec in ADAPTERS["python"](context)]
    for absent in ("pylint", "pyrefly", "complexipy"):
        check_not_in(absent, names)


def test_semgrep_leaves_out_what_the_guides_exclude(tmp_path: Path) -> None:
    """Os globs de `tree.guides.exclude` chegam ao `semgrep`."""
    (tmp_path / "paths.yaml").write_text(
        "tree:\n  guides:\n    exclude: ['gen/*']\n"
    )
    context = _context(tmp_path, tmp_path / "s", {"python": ["a.py"]})
    command = _by_name(ADAPTERS["python"](context))["semgrep"].command
    check_in("--exclude=gen/*", command)


PATHS_PYPROJECT = """\
[tool.ruff]
src = ["lib"]

[tool.ruff.format]
exclude = ["gen/**"]

[tool.pyrefly]
project-includes = ["src", "tests/**/*.py"]

[tool.complexipy]
paths = ["src"]
exclude = ["src/gen"]
"""


def test_rust_without_a_manifest_only_formats(tmp_path: Path) -> None:
    """Um `.rs` solto, como um modelo, não tem crate para o `cargo`."""
    context = _context(tmp_path, tmp_path / "s", {"rust": ["src/a.rs"]})
    (spec,) = ADAPTERS["rust"](context)
    check_equal(spec.name, "rustfmt")
    check_in("--check", spec.command)
    check_not_in("--check", spec.fix or [])
    check_equal(spec.command[-1], "src/a.rs")


def test_the_arguments_of_paths_yaml_reach_every_tool(tmp_path: Path) -> None:
    """Conferência e `--fix` de cada ferramenta levam os argumentos."""
    (tmp_path / "Cargo.toml").write_text("")
    files = {
        "python": ["a.py"],
        "bash": ["a.sh"],
        "rust": ["a.rs"],
        "c-cpp": ["a.c"],
        "dart": ["a.dart"],
    }
    context = _context(tmp_path, tmp_path / "s", files)
    names = ("ruff-format", "shfmt", "cargo-fmt", "dart-format")
    others = ("shellcheck", "cargo-clippy", "cargo-audit", "cargo-deny")
    context.extra = {n: [f"--x-{n}"] for n in (*names, *others)}
    context.extra["clang-format"] = ["--x-clang-format"]
    built = {
        spec.name: spec
        for language in files
        for spec in ADAPTERS[language](context)
    }
    for name, words in context.extra.items():
        check_in(words[0], built[name].command)
        if built[name].fix:
            check_in(words[0], built[name].fix or [])
    command = built["shfmt"].command
    check(command.index("--x-shfmt") < command.index("a.sh"))


def test_deptry_leaves_out_the_guides_globs(tmp_path: Path) -> None:
    """Os globs se somam ao `extend_exclude` do repositório."""
    (tmp_path / "pyproject.toml").write_text(
        '[tool.deptry]\nextend_exclude = ["own"]\n'
    )
    (tmp_path / "paths.yaml").write_text(
        "tree:\n  guides:\n    exclude: ['gen/*.py']\n"
    )
    context = _context(tmp_path, tmp_path / "s", {"python": ["a.py"]})
    command = _by_name(ADAPTERS["python"](context))["deptry"].command
    check_in("--extend-exclude=own", command)
    check_in(r"--extend-exclude=^gen/.*\.py$", command)


def test_codeclone_reads_a_copy_without_the_excluded_files(
    tmp_path: Path,
) -> None:
    """O `codeclone` não sabe excluir, então recebe uma cópia."""
    root = tmp_path / "repo"
    (root / "gen").mkdir(parents=True)
    for name in ("a.py", "gen/b.py", "codeclone.baseline.json"):
        (root / name).write_text("")
    context = _context(root, tmp_path / "s", {"python": ["a.py"]})
    spec = _by_name(ADAPTERS["python"](context))["codeclone"]
    check_equal(spec.command, ["codeclone", ".", "--fail-on-new"])
    (root / "paths.yaml").write_text(
        "tree:\n  guides:\n    exclude: ['gen/*']\n"
    )
    spec = _by_name(ADAPTERS["python"](context))["codeclone"]
    mirror = Path(spec.command[1])
    check((mirror / "a.py").is_file())
    check((mirror / "codeclone.baseline.json").is_file())
    check(not (mirror / "gen").exists())
    check_equal(spec.parse(f"{mirror}/a.py:3: x")[0].path, "a.py")


def _bash_codes(tmp_path: Path, text: str) -> list[tuple[str, int]]:
    """Roda a conferência de estilo de Bash sobre um script."""
    (tmp_path / "a.sh").write_text(text)
    context = _context(tmp_path, tmp_path / "s", {"bash": ["a.sh"]})
    call = _by_name(ADAPTERS["bash"](context))["bash-style"].call
    return [(f.code, f.line) for f in call()] if call else []


@pytest.mark.parametrize(
    ("script", "found"),
    [
        ("#!/bin/bash\n[[ -n x ]] && (( 1 ))\n", []),
        ("#!/usr/bin/env bash\ntrue\n", [("shebang", 1)]),
        ("#!/bin/bash -e\ntrue\n", [("shebang", 1)]),
        ("# shellcheck shell=bash\n", [("shebang", 1)]),
        ("", [("shebang", 1)]),
        (f"#!/bin/bash\n# {'é' * 78}\n", []),
        (f"#!/bin/bash\n# {'x' * 79}\n", [("line-length", 2)]),
        ("#!/bin/bash\nif [ -n x ]; then :; fi\n", [("double-bracket", 2)]),
        ("#!/bin/bash\n! test -f a || :\n", [("double-bracket", 2)]),
        ('#!/bin/bash\nx="$([ -n a ])"\n', [("double-bracket", 2)]),
        ("#!/bin/bash\n# [ x ]\necho '[ x ]' test\n", []),
        ("#!/bin/bash\ncat <<'EOF'\n[ x ]\nEOF\n", []),
        ("#!/bin/bash\nif then\n", [("parse", 0)]),
    ],
)
@pytest.mark.skipif(shutil.which("shfmt") is None, reason="needs shfmt")
def test_bash_style_follows_the_rules_of_the_guide(
    tmp_path: Path, script: str, found: list[tuple[str, int]]
) -> None:
    """Primeira linha, 80 colunas e `[[ ]]` saem como o guia pede."""
    check_equal(_bash_codes(tmp_path, script), found)


def _dart_package(tmp_path: Path) -> tuple[Path, Path]:
    """Cria um pacote Dart com links para dentro e para fora."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.dart").write_text("secret")
    root = tmp_path / "repo"
    for name in ("lib", "build", ".dart_tool/build", ".git"):
        (root / name).mkdir(parents=True)
    (root / "pubspec.yaml").write_text("name: a\n")
    (root / "lib" / "a.dart").write_text("int a = 0;\n")
    (root / "lib" / "in.dart").symlink_to("a.dart")
    (root / "lib" / "out.dart").symlink_to(outside / "secret.dart")
    (root / "lib" / "away").symlink_to(outside)
    for name in ("build/x", ".dart_tool/build/y", ".git/z"):
        (root / name).write_text("")
    entries = [
        {"name": "a", "rootUri": "../"},
        {"name": "b", "rootUri": "../../outside"},
    ]
    config_file = root / ".dart_tool" / "package_config.json"
    config_file.write_text(json.dumps({"packages": entries}))
    return root, outside


def _tree(root: Path) -> list[str]:
    """Lista tudo o que há numa árvore."""
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))


def test_dart_analyze_reads_a_copy_and_leaves_the_tree_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A análise roda numa cópia e o achado aponta para o original."""
    root, outside = _dart_package(tmp_path)
    before = _tree(root)
    seen: dict[str, object] = {}

    def fake(cmd: list[str], **options: Any) -> Any:
        copy = Path(options["cwd"])
        seen["cwd"] = copy
        seen["options"] = (copy / "analysis_options.yaml").is_file()
        seen["tree"] = _tree(copy)
        seen["linked"] = (copy / "lib" / "in.dart").resolve()
        seen["config"] = (copy / ".dart_tool/package_config.json").read_text()
        line = f"error - {copy}/lib/a.dart:1:1 - boom - some_code\n"
        return subprocess.CompletedProcess(cmd, 1, line, "")

    monkeypatch.setattr(dart, "run_tool", fake)
    context = _context(root, tmp_path / "s", {"dart": ["pubspec.yaml"]})
    call = _by_name(ADAPTERS["dart"](context))["dart-analyze"].call
    found = call() if call else []
    check_equal(_tree(root), before)
    check_equal([f.path for f in found], [f"{root}/lib/a.dart"])
    check_equal(seen["options"], True)
    copy = seen["cwd"]
    check(isinstance(copy, Path) and not copy.is_relative_to(root))
    check_equal(
        seen["tree"],
        [
            ".dart_tool",
            ".dart_tool/package_config.json",
            "analysis_options.yaml",
            "lib",
            "lib/a.dart",
            "lib/in.dart",
            "pubspec.yaml",
        ],
    )
    check_equal(seen["linked"], Path(f"{copy}/lib/a.dart"))
    config_text = str(seen["config"])
    check_in('"rootUri": "../"', config_text)
    check_in(outside.as_uri(), config_text)


def test_dart_analyze_uses_the_options_of_the_package_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Com opções próprias não há cópia, e o caminho leva o pacote."""
    package = tmp_path / "app"
    package.mkdir()
    (package / "pubspec.yaml").write_text("name: a\n")
    (package / "analysis_options.yaml").write_text("")
    folders: list[Path] = []

    def fake(cmd: list[str], **options: Any) -> Any:
        folders.append(options["cwd"])
        line = "error - lib/a.dart:1:1 - boom - some_code\n"
        return subprocess.CompletedProcess(cmd, 1, line, "")

    monkeypatch.setattr(dart, "run_tool", fake)
    files = {"dart": ["app/pubspec.yaml"]}
    context = _context(tmp_path, tmp_path / "s", files)
    call = _by_name(ADAPTERS["dart"](context))["dart-analyze"].call
    found = call() if call else []
    check_equal(folders, [package])
    check_equal([f.path for f in found], ["app/lib/a.dart"])
