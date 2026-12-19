"""Tests for the `libstdc++` with threads of `build-libs`."""

import json
from pathlib import Path
from typing import Any

import pytest
from libs_build_support import (
    calls,
    command_of,
    install_builder,
    install_image,
)
from multilib_support import FakeToolchain
from support import ISA, check, check_equal, check_in, check_is, check_not_in

from riscv_tools import cli, libs_build
from riscv_tools.cli.toolchain import build_setup
from riscv_tools.libs_build.integration import library_flags
from riscv_tools.libs_build.threads import headers_digest


def _port(root: Path) -> Path:
    """Write a FreeRTOS port's headers; give the `pthread` folder."""
    (root / "kernel").mkdir(parents=True)
    (root / "kernel" / "FreeRTOS.h").write_text("", "utf-8")
    (root / "pthread").mkdir()
    (root / "pthread" / "pthread.h").write_text("#define P 1\n", "utf-8")
    return root / "pthread"


@pytest.fixture(name="image")
def fake_image(tmp_path: Path) -> tuple[FakeToolchain, Path]:
    """Make a fake image with the default library and a builder."""
    fake = FakeToolchain(tmp_path / "toolchain", variants=[])
    fake.install()
    install_image(fake)
    return fake, install_builder(tmp_path / "bin")


def test_threads_make_another_library() -> None:
    """Model and headers are in the key; `single` is as before."""
    single = libs_build.CacheKey("rv32i", "ilp32", 32, "p", "g")
    posix = libs_build.CacheKey("rv32i", "ilp32", 32, "p", "g", "a")
    other = libs_build.CacheKey("rv32i", "ilp32", 32, "p", "g", "b")
    check_not_in("posix", single.folder_name())
    check_in("rv32i-ilp32-32-posix-", posix.folder_name())
    check(posix.folder_name() != other.folder_name())


def test_a_cxx_project_of_freertos_gets_posix(tmp_path: Path) -> None:
    """It takes C++, the kernel, the `pthread.h` and the generator."""
    pthread = _port(tmp_path)
    folders = [tmp_path / "kernel", pthread]
    config: dict[str, Any] = {"cxx": True, "libs_cache": "cache"}
    check_equal(libs_build.pthread_include(config, folders), pthread)
    check_is(libs_build.pthread_include(config, [pthread]), None)
    check_is(libs_build.pthread_include({"cxx": True}, folders), None)
    check_is(libs_build.pthread_include({"libs_cache": "c"}, folders), None)
    single = {**config, "threads": "single"}
    check_is(libs_build.pthread_include(single, folders), None)


def test_threads_asked_for_need_what_they_use(tmp_path: Path) -> None:
    """`posix` asked for fails without headers or generator."""
    pthread = _port(tmp_path)
    asked: dict[str, Any] = {"threads": "posix", "libs_cache": "cache"}
    check_equal(libs_build.pthread_include(asked, [pthread]), pthread)
    with pytest.raises(ValueError, match=r"pthread\.h"):
        libs_build.pthread_include(asked, [tmp_path / "kernel"])
    with pytest.raises(ValueError, match="libs-build"):
        libs_build.pthread_include({"threads": "posix"}, [pthread])
    with pytest.raises(ValueError, match="single or posix"):
        libs_build.pthread_include({"threads": "win32"}, [pthread])


def test_the_compile_generates_the_posix_libstdcxx(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """Even a variant of the image is generated, and only for C++."""
    fake, builder = image
    pthread = _port(tmp_path)
    cfg = {
        "toolchain": {
            "gcc": fake.gcc,
            "cxx": True,
            "libs_cache": "cache",
            "libs_build": str(builder),
        },
        "isa": ISA,
        "quartus": {"default_timeout_seconds": 5.0},
        "paths": {
            "include_dir": "kernel",
            "include_dirs": ["pthread"],
        },
    }
    toolchain = build_setup(cfg, tmp_path).toolchain_cfg
    check_equal(toolchain["pthread_include"], str(pthread))
    check_equal(library_flags(toolchain, "rv32i", "ilp32", False), [])
    flags = library_flags(toolchain, "rv32i", "ilp32", True)
    check(flags[0].startswith("-isystem"))
    check_in("-D_GLIBCXX_GTHREAD_USE_WEAK=0", flags)
    check_equal(calls(builder.parent), [f"rv32i ilp32 32 posix {pthread}"])


def test_the_command_builds_with_threads(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`--threads posix` needs the headers and says so in the answer."""
    fake, builder = image
    pthread = _port(tmp_path)
    argv = [
        "riscv-tools",
        *command_of(fake.gcc, tmp_path, builder, "rv32i"),
        "--json",
        "--threads",
        "posix",
    ]
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit) as stop:
        cli.main()
    check_equal(stop.value.code, 1)
    check_in("go together", capfd.readouterr().out)
    monkeypatch.setattr("sys.argv", [*argv, "--pthread-include", str(pthread)])
    with pytest.raises(SystemExit) as done:
        cli.main()
    check_equal(done.value.code, 0)
    data = json.loads(capfd.readouterr().out)["data"]
    check_equal(data["threads"], "posix")
    check_in("-D_GLIBCXX_GTHREAD_USE_WEAK=0", data["compile_flags"])


def test_threads_need_the_pthread_header(tmp_path: Path) -> None:
    """Uma pasta vazia ou inexistente não vira resumo de nada."""
    with pytest.raises(ValueError, match=r"no pthread\.h"):
        headers_digest(tmp_path / "missing")
