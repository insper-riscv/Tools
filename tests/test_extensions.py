"""Testes da tabela de extensões e do que se gera dela."""

from pathlib import Path

import pytest
import yaml
from support import check, check_equal, check_in, check_not_in

from riscv_tools.cli.parser import main
from riscv_tools.extensions import TABLE, load_table
from riscv_tools.extensions.blocks import merged, replace_region
from riscv_tools.extensions.sync import edits_of, sync
from riscv_tools.extensions.table import SECTIONS, TABLE_FILE, Table
from riscv_tools.extensions.vhdl import (
    constant_of,
    declarations,
    isa_string_lines,
    rule_asserts,
)

_ZFOO = {
    "name": "Zfoo",
    "constant": "ISA_ZFOO",
    "section": "base",
    "comment": "Extensão de teste; exige {Zicsr}.",
    "rank": 75,
    "matrix": True,
    "folder": "Zfoo",
    "boot": 45,
}
_ZFOO_RULE = {
    "when": ["Zfoo"],
    "requires": ["Zicsr"],
    "message": "Zfoo exige Zicsr",
}

_PATHS = """\
repository: Core
tree:
  identifier_folders: [I, Zicsr]
provides:
  constants:
    requires: []
    sources:
      - src/shared/word_consts.vhd
  Zicsr:
    requires: [constants]
    sources:
      - src/Zicsr/csr_decode.vhd
  trace:
    requires: []
    sources:
      - src/trace/trace_pkg.vhd
  core:
    requires: [constants, Zicsr, trace]
    sources:
      - src/core/core.vhd
  boot:
    requires: []
    sources:
      - src/Zicsr/boot.inc
"""

_FILES = {
    "paths.yaml": _PATHS,
    "profiles/matrix.yaml": (
        "extensions:\n  - {name: Zicsr,    config_key: ISA_ZICSR}\n"
        "mutually_exclusive:\n  - [Zicsr, Zicntr]\n"
    ),
    "profiles/rv32i.yaml": (
        "sources:\n  - src/shared/word_consts.vhd\n"
        "  - src/Zicsr/csr_decode.vhd\n  - src/core/core.vhd\n"
    ),
    "formal/netlist.py": (
        'HUB_SOURCES = (\n    SRC / "shared/control_unit.vhd",\n'
        '    SRC / "Zicsr/csr_decode.vhd",\n)\n'
        'HUB_EXTENSIONS = (\n    "-gisa_zicsr=true",\n)\n'
    ),
    "formal/configs.yaml": "all_decoders: ISA_ZICSR=true\n",
    "tests/boot/check.S": '#include "Zicsr/boot.inc"\n',
    "src/Zicsr/csr_value_consts.vhd": (
        "-- extensions:begin misa\n-- extensions:end misa\n"
    ),
    "src/shared/word_consts.vhd": "",
    "src/core/core.vhd": "",
    "src/Zicsr/csr_decode.vhd": "entity csr_decode is\n",
    "src/Zicsr/boot.inc": "",
    "src/Zfoo/zfoo_consts.vhd": "package zfoo_consts is\n",
    "src/Zfoo/zfoo_decode.vhd": (
        "use work.zfoo_consts.all;\nentity zfoo_decode is\n"
    ),
    "src/Zfoo/boot.inc": "",
}


def _with_zfoo(tmp_path: Path) -> Table:
    """Carrega a tabela do pacote com uma extensão de teste."""
    raw = yaml.safe_load(TABLE_FILE.read_text("utf-8"))
    raw["extensions"].append(_ZFOO)
    raw["rules"].append(_ZFOO_RULE)
    path = tmp_path / "table.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), "utf-8")
    return load_table(path)


def _write(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")
    return root


def _read(root: Path, name: str) -> str:
    return (root / name).read_text("utf-8")


def test_a_test_extension_enters_by_its_folder_and_the_table(
    tmp_path: Path,
) -> None:
    """Uma linha e uma pasta bastam para as listas do Core."""
    root = _write(tmp_path / "Core", _FILES)
    table = _with_zfoo(tmp_path)
    stale = sync(root, table)
    check_in("paths.yaml", stale)
    check_equal(_read(root, "paths.yaml"), _PATHS)
    sync(root, table, write=True)
    check_equal(sync(root, table), [])
    paths = yaml.safe_load(_read(root, "paths.yaml"))
    provides = paths["provides"]
    check_equal(provides["Zfoo"]["sources"], ["src/Zfoo/zfoo_decode.vhd"])
    check_in("Zfoo", provides["core"]["requires"])
    check_in("src/Zfoo/zfoo_consts.vhd", provides["constants"]["sources"])
    check_in("src/Zfoo/boot.inc", provides["boot"]["sources"])
    check_in("Zfoo", paths["tree"]["identifier_folders"])
    profile = _read(root, "profiles/rv32i.yaml")
    check(
        profile.index("zfoo_consts.vhd") < profile.index("zfoo_decode.vhd"),
        "the package comes before the unit that uses it",
    )
    check_in("name: Zfoo,", _read(root, "profiles/matrix.yaml"))
    check_in("Zfoo/zfoo_decode.vhd", _read(root, "formal/netlist.py"))
    check_in("-gisa_zfoo=true", _read(root, "formal/netlist.py"))
    check_in("ISA_ZFOO=true", _read(root, "formal/configs.yaml"))
    check_in('"Zfoo/boot.inc"', _read(root, "tests/boot/check.S"))


def test_the_config_pkg_of_a_new_extension(tmp_path: Path) -> None:
    """A declaração, o nome e a dependência saem da linha nova."""
    table = _with_zfoo(tmp_path)
    text = declarations(table, "base", constant_of, lambda _: "false")
    check_in("-- Extensão de teste; exige ISA_ZICSR.", text)
    check_in("constant ISA_ZFOO", text)
    check_in(
        'add_if(ISA_ZFOO, "_zfoo");', isa_string_lines(table, constant_of)
    )
    check_in("not ISA_ZFOO or ISA_ZICSR", rule_asserts(table, constant_of))


def test_the_common_components_and_the_platform(tmp_path: Path) -> None:
    """Os trechos do `config_pkg` e os includes do boot do Platform."""
    regions = "".join(
        f"-- extensions:begin {name}\n-- extensions:end {name}\n"
        for name in (
            *SECTIONS,
            "isa_string",
            "rules",
            "parameters",
            "parameter_rules",
        )
    )
    common = _write(
        tmp_path / "cc",
        {
            "paths.yaml": "repository: Common-Components\n",
            "src/config_pkg.vhd": regions,
        },
    )
    check_equal(sync(common, write=True), ["src/config_pkg.vhd"])
    check_equal(sync(common), [])
    include = '#include "../../../Core/src/Zicsr/boot.inc"\n'
    platform = _write(
        tmp_path / "platform",
        {
            "paths.yaml": "repository: Platform\n",
            "src/boot/boot_core.S": include,
            "Core/src/Zicsr/boot.inc": "",
            "Core/src/Zifencei/boot.inc": "",
        },
    )
    sync(platform, write=True)
    check_in(
        '"../../../Core/src/Zifencei/boot.inc"',
        _read(platform, "src/boot/boot_core.S"),
    )


def test_a_folder_without_vhdl_is_not_required(tmp_path: Path) -> None:
    """O `Zicsr` não exige o que o Core ainda não tem."""
    root = _write(tmp_path / "Core", _FILES)
    table = _with_zfoo(tmp_path)
    sync(root, table, write=True)
    provides = yaml.safe_load(_read(root, "paths.yaml"))["provides"]
    for absent in ("Sdext", "U", "Smpmp", "Smrnmi"):
        check_not_in(absent, provides["Zicsr"]["requires"])


def test_the_csr_folders_are_required_by_zicsr(tmp_path: Path) -> None:
    """Com as pastas `U`, `Smpmp` e `Smrnmi`, o `Zicsr` as exige."""
    units = {
        f"src/{name}/{name.lower()}_bank.vhd": f"entity {name}_bank is\n"
        for name in ("U", "Smpmp", "Smrnmi")
    }
    root = _write(tmp_path / "Core", _FILES | units)
    table = _with_zfoo(tmp_path)
    sync(root, table, write=True)
    check_equal(sync(root, table), [])
    provides = yaml.safe_load(_read(root, "paths.yaml"))["provides"]
    for name in ("U", "Smpmp", "Smrnmi"):
        check_in(name, provides["Zicsr"]["requires"])
        check_not_in(name, provides["core"]["requires"])


def test_a_shared_folder_requires_its_extension_folders(
    tmp_path: Path,
) -> None:
    """O `Smpmp` exige o `Smepmp`, que fica fora do `core`."""
    units = {
        f"src/{name}/{name.lower()}_bank.vhd": f"entity {name}_bank is\n"
        for name in ("Smpmp", "Smepmp")
    }
    component = (
        "  Smpmp:\n    requires: [constants]\n    sources:\n"
        "      - src/Smpmp/smpmp_bank.vhd\n  trace:\n"
    )
    paths = _PATHS.replace("  trace:\n", component)
    root = _write(
        tmp_path / "Core", _FILES | units | {"paths.yaml": paths}
    )
    table = _with_zfoo(tmp_path)
    sync(root, table, write=True)
    check_equal(sync(root, table), [])
    provides = yaml.safe_load(_read(root, "paths.yaml"))["provides"]
    check_equal(provides["Smpmp"]["requires"], ["constants", "Smepmp"])
    check_not_in("Smepmp", provides["core"]["requires"])


def test_every_include_block_of_the_boot_is_rewritten(
    tmp_path: Path,
) -> None:
    """Os dois ramos do `#if` recebem os fragmentos."""
    near = '#include "../../Core/src/Zicsr/boot.inc"'
    far = '#include "../../../Core/src/Zicsr/boot.inc"'
    platform = _write(
        tmp_path,
        {
            "paths.yaml": "repository: Platform\n",
            "src/boot/boot_core.S": f"#if A\n{near}\n#else\n{far}\n#endif\n",
            "Core/src/Zicsr/boot.inc": "",
            "Core/src/Zifencei/boot.inc": "",
        },
    )
    check_equal(sync(platform, write=True), ["src/boot/boot_core.S"])
    text = _read(platform, "src/boot/boot_core.S")
    check_in(
        f'{near}\n#include "../../Core/src/Zifencei/boot.inc"\n#else\n', text
    )
    added = '#include "../../../Core/src/Zifencei/boot.inc"'
    check_in(f"{far}\n{added}\n#endif\n", text)
    check_equal(sync(platform), [])


def test_a_missing_submodule_does_not_erase_the_includes(
    tmp_path: Path,
) -> None:
    """Sem o Core o comando falha em vez de apagar os includes."""
    root = _write(
        tmp_path,
        {
            "paths.yaml": "repository: Platform\n",
            "src/boot/boot_core.S": '#include "x/boot.inc"\n',
        },
    )
    with pytest.raises(ValueError, match="submodule"):
        sync(root, write=True)


def test_the_command_reports_and_rewrites(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`extensions` sai com 1 no desatualizado e `--write` resolve."""
    root = _write(tmp_path / "Core", _FILES)
    _with_zfoo(tmp_path)
    args = ["riscv-tools", "--root", str(root), "extensions"]
    args += ["--table", str(tmp_path / "table.yaml")]
    monkeypatch.setattr("sys.argv", args)
    with pytest.raises(SystemExit):
        main()
    check_in("out of date", capsys.readouterr().out)
    monkeypatch.setattr("sys.argv", [*args, "--write"])
    main()
    monkeypatch.setattr("sys.argv", args)
    main()


def test_a_repository_without_generated_files_is_refused(
    tmp_path: Path,
) -> None:
    """Um repositório sem nada da tabela é um erro, não um passe."""
    root = _write(tmp_path, {"paths.yaml": "repository: Memory\n"})
    with pytest.raises(ValueError, match="Memory"):
        edits_of(root)


def test_the_table_refuses_a_name_it_does_not_have(tmp_path: Path) -> None:
    """Uma regra com um nome desconhecido não carrega."""
    raw = yaml.safe_load(TABLE_FILE.read_text("utf-8"))
    raw["rules"].append({"when": ["Zx"], "requires": [], "message": "x"})
    path = tmp_path / "table.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), "utf-8")
    with pytest.raises(ValueError, match="Zx"):
        load_table(path)


def test_the_derived_lists_of_the_table() -> None:
    """As listas que o Tools usa saem da tabela."""
    check_equal(TABLE.extra_names()[:3], ("Ztso", "Zihintntl", "Zihintpause"))
    check_equal(
        TABLE.needing("Zicsr"),
        ("Interrupts", "Sdext", "Sdtrig", "Smrnmi", "AccessFaults", "U"),
    )
    check_in(("M", "Zmmul"), TABLE.implications())


def test_blocks_keep_what_is_right() -> None:
    """Um trecho que difere só no alinhamento não é reescrito."""
    text = "-- extensions:begin a\n  x   : y;\n-- extensions:end a\n"
    check_equal(replace_region(text, "a", "  x : y;"), text)
    check_equal(
        merged(["keep", "m1", "m2"], ["m2", "m3"], lambda i: i[0] == "m"),
        ["keep", "m2", "m3"],
    )
