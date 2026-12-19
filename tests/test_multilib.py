"""Tests for `check-multilib`."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from multilib_support import FakeToolchain, member
from support import check, check_equal, check_false, check_in, check_not_in

from riscv_tools import cli, multilib
from riscv_tools.libs_build import BUILDER, generator_available
from riscv_tools.libs_build.image import root_libgcc_only, toolchain_prefix
from riscv_tools.multilib.arch import parse_arch
from riscv_tools.multilib.objects import abi_of_header, parse_readelf

# `e_flags` da psABI: ABI de float `d` e a base E.
FLOAT_D = 4
RVE = 8
IM = "rv32i2p1_m2p0_zmmul1p0"
IMFD = "rv32i2p1_m2p0_f2p2_d2p2_zicsr2p0_zmmul1p0"
needs_toolchain = pytest.mark.skipif(
    shutil.which(multilib.GCC) is None,
    reason=f"needs {multilib.GCC} on PATH",
)


@pytest.fixture(name="fake")
def fake_toolchain(tmp_path: Path) -> FakeToolchain:
    """Make a toolchain with the default library and `rv32im`."""
    fake = FakeToolchain(
        tmp_path / "toolchain",
        variants=[
            "rv32im/ilp32",
            "rv32imfd/ilp32",
            "rv32imac/ilp32",
            "rv32if_zicsr/ilp32",
        ],
    )
    fake.install()
    fake.request("rv32im", "ilp32", IM, "rv32im/ilp32")
    fake.libraries("rv32im/ilp32", IM)
    return fake


def _check(fake: FakeToolchain, march: str, abi: str) -> multilib.Result:
    """Check a pair with the fake toolchain."""
    toolchain = multilib.Toolchain(fake.gcc, multilib.readelf_of(fake.gcc))
    return multilib.check_request(toolchain, march, abi)


def _codes(result: multilib.Result, severity: str = "error") -> set[str]:
    """Collect the codes of the findings of one severity."""
    return {f.code for f in result.findings if f.severity == severity}


def test_the_arch_string_gives_names_without_versions() -> None:
    """Versions go away, in attributes and in `-march` values."""
    found = parse_arch("rv32i2p1_m2p0_zicsr2p0_zve32x1p0_zvl32b1p0")
    check_equal(found.xlen, 32)
    check_equal(found.names, {"i", "m", "zicsr", "zve32x", "zvl32b"})
    check_equal(parse_arch("rv64imafdc_zba").names, set("imafdc") | {"zba"})
    with pytest.raises(ValueError, match="architecture string"):
        parse_arch("x86")


def test_the_header_flags_name_the_abi() -> None:
    """The float and E bits of `e_flags` become the ABI name."""
    check_equal(abi_of_header(32, 0), "ilp32")
    check_equal(abi_of_header(32, RVE), "ilp32e")
    check_equal(abi_of_header(32, FLOAT_D | 1), "ilp32d")
    check_equal(abi_of_header(64, 2), "lp64f")


def test_readelf_output_is_read_member_by_member() -> None:
    """Each member of an archive keeps its name and attribute."""
    text = member("rv32i2p1", name="a.o") + member(None, name="b.o")
    found = parse_readelf(text, "x.a")
    check_equal([info.name for info in found], ["a.o", "b.o"])
    check(found[1].arch is None)


def test_the_library_of_the_request_passes(fake: FakeToolchain) -> None:
    """The variant built for the request has no finding."""
    result = _check(fake, "rv32im", "ilp32")
    check(result.ok)
    check_equal(result.multilib, "rv32im/ilp32")
    check_equal(result.findings, ())


def test_unused_extensions_are_told_without_failing(
    fake: FakeToolchain,
) -> None:
    """A library that leaves out an extension only gets a note."""
    fake.request("rv32im_zbb", "ilp32", f"{IM}_zbb1p0", "rv32im/ilp32")
    result = _check(fake, "rv32im_zbb", "ilp32")
    check(result.ok)
    check_equal(result.unused, ("zbb",))
    check_equal(_codes(result, "note"), {"unused-extension"})


def test_a_library_with_an_extension_to_spare_fails(
    fake: FakeToolchain,
) -> None:
    """A library with float serves no core without it."""
    fake.request("rv32imc", "ilp32", f"{IM}_c2p0", "rv32imfd/ilp32")
    fake.libraries("rv32imfd/ilp32", IMFD)
    result = _check(fake, "rv32imc", "ilp32")
    check_equal(_codes(result), {"extra-extension"})
    check_in("d, f, zicsr", result.findings[0].message)


def test_a_library_of_another_abi_fails(fake: FakeToolchain) -> None:
    """The header flags of the objects decide, not the folder name."""
    fake.libraries("rv32im/ilp32", IM, flags=FLOAT_D)
    result = _check(fake, "rv32im", "ilp32")
    check_equal(_codes(result), {"abi-mismatch"})
    check_in("ilp32d, not ilp32", result.findings[0].message)


def test_a_64_bit_request_in_the_default_folder_fails(
    fake: FakeToolchain,
) -> None:
    """A width nothing is built for falls to the 32 bit default."""
    fake.request("rv64i", "lp64", "rv64i2p1", ".", xlen=64)
    result = _check(fake, "rv64i", "lp64")
    check_equal(
        _codes(result), {"root-fallback", "wrong-width", "abi-mismatch"}
    )


def test_a_silent_fall_to_the_default_library_fails(
    fake: FakeToolchain,
) -> None:
    """The `rv32im` library fits, so the default one is a loss."""
    fake.request("rv32imc_zfh", "ilp32", f"{IM}_c2p0_zfh1p0", ".")
    result = _check(fake, "rv32imc_zfh", "ilp32")
    check_equal(_codes(result), {"root-fallback"})
    check_in("rv32im would serve it better", result.findings[0].message)


def test_the_default_library_serves_what_no_variant_tells_apart(
    fake: FakeToolchain,
) -> None:
    """`Zicsr` comes only with `F` in the variants, so it is right."""
    fake.request("rv32i_zicsr", "ilp32", "rv32i2p1_zicsr2p0", ".")
    result = _check(fake, "rv32i_zicsr", "ilp32")
    check(result.ok)
    check_equal(result.unused, ("zicsr",))


def test_a_march_the_gcc_refuses_fails(fake: FakeToolchain) -> None:
    """The message of the compiler reaches the finding."""
    result = _check(fake, "rv32imafdq", "ilp32d")
    check_equal(_codes(result), {"march-refused"})
    check_in("bad -march rv32imafdq", result.findings[0].message)


def test_a_library_without_the_attribute_fails(
    fake: FakeToolchain,
) -> None:
    """What cannot be checked does not pass."""
    fake.libraries("rv32im/ilp32", None, names=("libc.a",))
    result = _check(fake, "rv32im", "ilp32")
    check_equal(_codes(result), {"no-arch-attribute"})
    check_in("libc.a records no architecture", result.findings[0].message)


def test_some_objects_without_the_attribute_only_get_a_note(
    fake: FakeToolchain,
) -> None:
    """The rest of the archive is still checked."""
    archive = fake.root / "lib" / "rv32im" / "ilp32" / "libc.a"
    archive.write_text(member(IM, name="a.o") + member(None, name="b.o"))
    result = _check(fake, "rv32im", "ilp32")
    check(result.ok)
    check_equal(_codes(result, "note"), {"partial-arch-attribute"})


def test_a_missing_c_library_fails_and_a_missing_cxx_one_warns(
    fake: FakeToolchain,
) -> None:
    """A C program cannot link without `libc.a`."""
    folder = fake.root / "lib" / "rv32im" / "ilp32"
    (folder / "libc.a").unlink()
    (folder / "libstdc++.a").unlink()
    result = _check(fake, "rv32im", "ilp32")
    check_equal(_codes(result), {"library-missing"})
    check_equal(_codes(result, "warning"), {"library-missing"})


def _without_prebuilt(fake: FakeToolchain) -> multilib.Toolchain:
    """Leave the variant `rv32im` with its `libgcc` only."""
    folder = fake.root / "lib" / "rv32im" / "ilp32"
    for path in folder.iterdir():
        if path.name != "libgcc.a":
            path.unlink()
    return multilib.Toolchain(fake.gcc, multilib.readelf_of(fake.gcc))


def test_a_variant_the_generator_serves_passes(
    fake: FakeToolchain,
) -> None:
    """The fallback files are not read; the variant is still checked."""
    toolchain = _without_prebuilt(fake)
    result = multilib.check_request(toolchain, "rv32im", "ilp32", True)
    check(result.ok, str(result.findings))
    check_equal(_codes(result, "note"), {"library-generated"})
    check_equal([lib.name for lib in result.libraries], ["libgcc.a"])
    check_equal(result.multilib, "rv32im/ilp32")


def test_a_libgcc_the_image_lacks_is_generated(
    fake: FakeToolchain,
) -> None:
    """The `libgcc` of another folder is not read for the variant."""
    toolchain = _without_prebuilt(fake)
    (fake.root / "lib" / "rv32im" / "ilp32" / "libgcc.a").unlink()
    result = multilib.check_request(toolchain, "rv32im", "ilp32", True)
    check(result.ok, str(result.findings))
    check_equal(result.libraries, ())
    check_in("libgcc.a", " ".join(f.message for f in result.findings))


def test_no_library_and_no_generator_still_fails(
    fake: FakeToolchain,
) -> None:
    """Without either, a missing `libc.a` is an error."""
    toolchain = _without_prebuilt(fake)
    for name in ("libc.a", "libm.a", "crt0.o"):
        (fake.root / "lib" / name).unlink()
    result = multilib.check_request(toolchain, "rv32im", "ilp32")
    check_equal(_codes(result), {"library-missing"})
    served = multilib.check_request(toolchain, "rv32im", "ilp32", True)
    check(served.ok, str(served.findings))


def test_the_command_takes_the_generator_into_account(
    fake: FakeToolchain,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`check-multilib` passes with `libs-build` and its sources."""
    _without_prebuilt(fake)
    builder = tmp_path / "libs-build"
    builder.write_text("#!/bin/sh\n", "utf-8")
    builder.chmod(0o755)
    for name in ("gcc", "picolibc"):
        (tmp_path / "libs-src" / name).mkdir(parents=True)
    monkeypatch.setenv("LIBS_SRC", str(tmp_path / "libs-src"))
    command = f"check-multilib --march rv32im --mabi ilp32 --gcc {fake.gcc}"
    status, out, _ = _run(
        monkeypatch, capfd, *command.split(), f"--libs-build={builder}"
    )
    check_equal(status, 0)
    check_in("[library-generated]", out)


def _platform(path: Path, *extensions: str, base: str = "I") -> None:
    """Write a platform with a `core` block."""
    path.parent.mkdir(parents=True, exist_ok=True)
    core = {"xlen": 32, "base": base, "extensions": list(extensions)}
    path.write_text(yaml.safe_dump({"core": core}))


def _matrix(path: Path) -> None:
    """Write a specification with the profiles `rv32i` and `rv32im`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    spec = {
        "base": "rv32i",
        "extensions": [
            {"name": "M", "config_key": "ISA_M", "base_letter": "m"}
        ],
    }
    path.write_text(yaml.safe_dump(spec))


def test_platforms_and_specifications_are_found(tmp_path: Path) -> None:
    """`--all` takes `core` blocks and profile lists, and no other."""
    _platform(tmp_path / "board" / "platform.yaml", "M")
    _platform(tmp_path / "build" / "platform.yaml", "Zicond")
    _matrix(tmp_path / "profiles" / "matrix.yaml")
    (tmp_path / "other.yaml").write_text("extensions: [a]\n")
    (tmp_path / "bad.yaml").write_text(": [")
    found, broken = multilib.discover([tmp_path])
    check_equal([r.march for r in found], ["rv32im", "rv32i", "rv32im"])
    check_equal(broken, [])


def test_the_hints_of_a_target_join_its_extensions(
    tmp_path: Path,
) -> None:
    """A target of `new-project` lists the hints apart."""
    core = {
        "xlen": 32,
        "base": "I",
        "extensions": ["M"],
        "hints": ["Zihintpause"],
    }
    (tmp_path / "fpga.yaml").write_text(yaml.safe_dump({"core": core}))
    found, broken = multilib.discover([tmp_path])
    check_equal([r.march for r in found], ["rv32im_zihintpause"])
    check_equal(broken, [])


def test_an_invalid_platform_is_reported(tmp_path: Path) -> None:
    """A `core` block with an unknown extension is not skipped."""
    _platform(tmp_path / "platform.yaml", "Zfoo")
    found, broken = multilib.discover([tmp_path])
    check_equal(found, [])
    check_in("Zfoo", broken[0])


def test_a_folder_without_platforms_is_an_error(tmp_path: Path) -> None:
    """A wrong path does not pass with nothing to check."""
    with pytest.raises(ValueError, match="no platform"):
        multilib.discover([tmp_path])
    with pytest.raises(ValueError, match="not a directory"):
        multilib.discover([tmp_path / "missing"])


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str, str]:
    """Run the CLI and give its status and outputs."""
    monkeypatch.setattr("sys.argv", ["riscv-tools", *args])
    status = 0
    try:
        cli.main()
    except SystemExit as stop:
        status = stop.code if isinstance(stop.code, int) else 1
        if isinstance(stop.code, str):
            print(stop.code)
    out, err = capfd.readouterr()
    return status, out, err


def test_the_command_passes_and_fails_by_status(
    fake: FakeToolchain,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Exit 0 when the libraries serve, 1 when they do not."""
    command = ["check-multilib", "--gcc", fake.gcc]
    status, out, _ = _run(
        monkeypatch, capfd, *command, "--march", "rv32im", "--mabi", "ilp32"
    )
    check_equal(status, 0)
    check_in("OK   rv32im / ilp32 -> rv32im/ilp32", out)
    status, out, _ = _run(
        monkeypatch, capfd, *command, "--march", "rv32q", "--mabi", "ilp32"
    )
    check_equal(status, 1)
    check_in("[march-refused]", out)


def test_the_command_writes_the_json_document(
    fake: FakeToolchain,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`--json` answers with the envelope of the Tools."""
    fake.libraries("rv32im/ilp32", IMFD)
    status, out, _ = _run(
        monkeypatch,
        capfd,
        "--profile",
        "rv32im",
        "check-multilib",
        "--gcc",
        fake.gcc,
        "--json",
    )
    document: dict[str, Any] = json.loads(out)
    check_equal(status, 1)
    check_false(document["ok"])
    check_equal(document["command"], "check-multilib")
    check_equal(document["error"]["code"], "check_failed")
    found = document["data"]["requests"][0]
    check_equal(found["sources"], ["profile rv32im"])
    check_equal(found["findings"][0]["code"], "extra-extension")
    check_in("d", found["libraries"][0]["extensions"])


def test_the_command_checks_each_pair_once(
    fake: FakeToolchain,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Platforms and profiles of the same pair share one result."""
    project = tmp_path / "project"
    _platform(project / "platform.yaml", "M")
    _matrix(project / "matrix.yaml")
    status, out, _ = _run(
        monkeypatch,
        capfd,
        "--root",
        str(project),
        "check-multilib",
        "--gcc",
        fake.gcc,
        "--all",
    )
    check_equal(status, 0)
    check_in("2 request(s) checked, 0 failed", out)
    check_in("project/matrix.yaml:rv32im, project/platform.yaml", out)


def test_a_profile_replaces_the_one_of_the_platform(
    fake: FakeToolchain,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """The extras of the platform stay, as with every command."""
    _platform(tmp_path / "platform.yaml", "Zicond", "Zihintpause")
    command = ["check-multilib", "--gcc", fake.gcc, "--platform"]
    _, out, _ = _run(
        monkeypatch,
        capfd,
        "--root",
        str(tmp_path),
        "--profile",
        "rv32im",
        *command,
        "platform.yaml",
    )
    check_in("rv32im_zihintpause / ilp32", out)
    check_not_in("zicond", out)


@pytest.mark.parametrize(
    "options",
    [
        [],
        ["--march", "rv32i"],
        ["--march", "rv32i", "--mabi", "ilp32", "--all"],
    ],
)
def test_the_command_takes_one_mode(
    options: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """No request, half a pair and two modes are refused."""
    status, out, _ = _run(monkeypatch, capfd, "check-multilib", *options)
    check_equal(status, 1)
    check_in("check-multilib:", out)


@needs_toolchain
def test_the_real_gcc_serves_the_default_pair() -> None:
    """The default library is the one of `rv32i`."""
    toolchain = multilib.Toolchain(
        multilib.GCC, multilib.readelf_of(multilib.GCC)
    )
    result = multilib.check_request(toolchain, "rv32i", "ilp32")
    check(result.ok, str(result.findings))
    check_equal(result.multilib, ".")
    check_in("i", result.libraries[0].extensions)


@needs_toolchain
def test_the_real_gcc_counts_the_float_that_v_implies() -> None:
    """`V` brings `F` and `D`, so their library adds no instruction."""
    toolchain = multilib.Toolchain(
        multilib.GCC, multilib.readelf_of(multilib.GCC)
    )
    generator = generator_available(BUILDER, multilib.GCC)
    result = multilib.check_request(toolchain, "rv32imv", "ilp32", generator)
    check(result.ok, str(result.findings))
    read = {lib.name: lib for lib in result.libraries}
    if "libgcc.a" in read:
        check_in("d", read["libgcc.a"].extensions)
    else:
        check(root_libgcc_only(toolchain_prefix(multilib.GCC)))


@needs_toolchain
def test_the_real_gcc_refuses_q() -> None:
    """The compiler of the image has no `Q`."""
    toolchain = multilib.Toolchain(
        multilib.GCC, multilib.readelf_of(multilib.GCC)
    )
    result = multilib.check_request(toolchain, "rv32imafdq", "ilp32d")
    check_equal(_codes(result), {"march-refused"})


def test_an_archive_without_objects_has_nothing_to_check(
    fake: FakeToolchain,
) -> None:
    """The `libm.a` of a libc that keeps the math inside it."""
    (fake.root / "lib" / "rv32im" / "ilp32" / "libm.a").write_text("")
    result = _check(fake, "rv32im", "ilp32")
    check(result.ok)
    check_equal(_codes(result, "note"), {"empty-library"})
