"""Tests for `build-libs --rust`, with a fake `rustc` and `cargo`."""

import json
from pathlib import Path

import pytest
from support import check, check_equal, check_in

from riscv_tools import cli, libs_build
from riscv_tools.libs_build.rust import verify
from riscv_tools.libs_build.rust_target import target_for

KNOWN = frozenset({"m", "a", "c", "e", "zba", "zbb", "zca", "zmmul"})
_RUSTC = """#!/bin/sh
case "$1" in
  -vV) printf 'release: 1.100.1\\ncommit-hash: abc123\\n' ;;
  --print)
    if [ "$2" = sysroot ]; then echo /opt/rust/toolchain; else
      printf 'Target features:\\n    a - Atomics\\n'
      printf '    c - Compressed\\n    m - Multiply\\n'
    fi ;;
esac
"""
_CARGO = """#!/bin/sh
here="$(dirname "$0")"
echo "$RUSTC_BOOTSTRAP|$RUSTFLAGS|$*" >>"$here/calls.txt"
[ -e "$here/fail" ] && exit 101
while [ "$#" -gt 0 ]; do
  case "$1" in
    --target) target="$2" ;;
    --target-dir) out="$2" ;;
  esac
  shift
done
name="$(basename "$target" .json)"
mkdir -p "$out/$name/release/deps"
for lib in core alloc rv32_build_std; do
  file="$out/$name/release/deps/lib$lib-1.rlib"
  echo "$lib" >"$file"
  printf '{"reason":"compiler-artifact","filenames":["%s"]}\n' "$file"
done
echo '{"reason":"build-finished","success":true}'

"""


@pytest.fixture(name="tools")
def fake_tools(tmp_path: Path) -> libs_build.RustTools:
    """Write a fake `rustc` and `cargo`."""
    folder = tmp_path / "bin"
    folder.mkdir()
    for name, text in (("rustc", _RUSTC), ("cargo", _CARGO)):
        (folder / name).write_text(text, "utf-8")
        (folder / name).chmod(0o755)
    return libs_build.RustTools(str(folder / "rustc"), str(folder / "cargo"))


def test_the_target_follows_the_core() -> None:
    """The base, the A and the unknown names pick the target."""
    plain = target_for("rv32im_zmmul_zba", "ilp32", KNOWN)
    check_equal(plain.name, "riscv32i-unknown-none-elf")
    check_equal(plain.features, "+m,+zba")
    check_equal(target_for("rv32i_zmmul", "ilp32", KNOWN).features, "+zmmul")
    check_equal(plain.spec, "")
    atomic = target_for("rv32ia", "ilp32", KNOWN)
    check_equal(atomic.name, "riscv32imac-unknown-none-elf")
    check_equal(atomic.features, "-c,-m")
    embedded = target_for("rv32ec_zicond", "ilp32e", KNOWN)
    check_equal(embedded.name, "riscv32e-unknown-none-elf")
    check_equal(embedded.features, "+c")


def test_a_64_bit_core_gets_a_specification() -> None:
    """Without A the atomics of the specification are forced."""
    found = target_for("rv64im_zbb", "lp64", KNOWN)
    spec = json.loads(found.spec)
    check_equal(found.name, "riscv64i-unknown-none-elf")
    check_equal(found.features, "")
    check_equal(spec["features"], "+forced-atomics,+m,+zbb")
    check_equal(spec["atomic-cas"], False)
    check_equal(spec["llvm-abiname"], "lp64")
    wide = json.loads(target_for("rv64ea", "lp64e", KNOWN).spec)
    check_equal(wide["features"], "+a,+e")
    check_equal(wide["atomic-cas"], True)


def test_a_float_abi_has_no_target() -> None:
    """The cores of the Tools pass no float in registers."""
    with pytest.raises(libs_build.LibsBuildError, match="ilp32f"):
        target_for("rv32if", "ilp32f", KNOWN)


def test_core_is_built_once_and_used_as_sysroot(
    tools: libs_build.RustTools, tmp_path: Path
) -> None:
    """The second request calls no `cargo`; debug info stays on."""
    cache = libs_build.Cache(tmp_path / "cache")
    request = ("rv32imc_zicsr", "ilp32")
    first = libs_build.resolve_rust(tools, request, cache)
    second = libs_build.resolve_rust(tools, request, cache)
    check_equal(second.folder, first.folder)
    calls = (tmp_path / "bin" / "calls.txt").read_text("utf-8")
    check_equal(len(calls.splitlines()), 1)
    check_in("1|-Cembed-bitcode=yes -Ctarget-feature=+c,+m|", calls)
    check_in("-Zbuild-std=core,alloc", calls)
    check_equal(first.target, "riscv32i-unknown-none-elf")
    check_equal(first.rustflags()[0], f"--sysroot={first.sysroot}")
    check_equal(first.cargo_flags(), [])
    library = (
        (first.sysroot or tmp_path) / "lib/rustlib" / first.target / "lib"
    )
    names = sorted(path.name for path in library.iterdir())
    check_equal(names, ["liballoc-1.rlib", "libcore-1.rlib"])
    (library / "libcore-1.rlib").write_text("changed", "utf-8")
    folder = first.folder or tmp_path
    check_in("libcore-1.rlib", " ".join(verify(folder, first.key)))


def test_a_64_bit_build_passes_the_specification(
    tools: libs_build.RustTools, tmp_path: Path
) -> None:
    """The target is the JSON file, which the `cargo` reads as such."""
    cache = libs_build.Cache(tmp_path / "cache")
    found = libs_build.resolve_rust(tools, ("rv64im", "lp64"), cache)
    check(found.target.endswith("riscv64i-unknown-none-elf.json"))
    check(Path(found.target).is_file())
    check_equal(found.cargo_flags(), ["-Zjson-target-spec"])


def test_a_failed_cargo_leaves_nothing(
    tools: libs_build.RustTools, tmp_path: Path
) -> None:
    """The status is in the error and no folder is kept."""
    (tmp_path / "bin" / "fail").write_text("", "utf-8")
    cache = libs_build.Cache(tmp_path / "cache")
    with pytest.raises(libs_build.LibsBuildError, match="status 101"):
        libs_build.resolve_rust(tools, ("rv32i", "ilp32"), cache)
    left = [p for p in (tmp_path / "cache").iterdir() if p.suffix != ".lock"]
    check_equal(left, [])


def test_the_command_answers_for_rust(
    tools: libs_build.RustTools,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`--json` gives the target, the flags and the GDB script."""
    argv = [
        "riscv-tools",
        "build-libs",
        "--rust",
        "--rustc",
        tools.rustc,
        "--cargo",
        tools.cargo,
        "--cache",
        str(tmp_path / "cache"),
        "--march",
        "rv32im",
        "--mabi",
        "ilp32",
        "--json",
    ]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 0)
    data = json.loads(capfd.readouterr().out)["data"]
    check_equal(data["lang"], "rust")
    check_equal(data["target"], "riscv32i-unknown-none-elf")
    check_equal(data["rustflags"][1], "-Ctarget-feature=+m")
    script = Path(data["gdbinit"]).read_text("utf-8")
    check_in("substitute-path /rustc/abc123 /opt/rust/toolchain", script)
