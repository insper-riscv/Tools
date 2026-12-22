"""Testes da `libstdc++` com threads do `build-libs`."""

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
from support import ISA, tc

from riscv_tools import cli, libs_build
from riscv_tools.cli.toolchain import build_setup
from riscv_tools.libs_build.integration import library_flags
from riscv_tools.libs_build.threads import headers_digest


def _port(root: Path) -> Path:
    """Grava os headers de um port FreeRTOS e dá a pasta `pthread`."""
    (root / "kernel").mkdir(parents=True)
    (root / "kernel" / "FreeRTOS.h").write_text("", "utf-8")
    (root / "pthread").mkdir()
    (root / "pthread" / "pthread.h").write_text("#define P 1\n", "utf-8")
    return root / "pthread"


@pytest.fixture(name="image")
def fake_image(tmp_path: Path) -> tuple[FakeToolchain, Path]:
    """Monta imagem falsa com a biblioteca padrão e um construtor."""
    fake = FakeToolchain(tmp_path / "toolchain", variants=[])
    fake.install()
    install_image(fake)
    return fake, install_builder(tmp_path / "bin")


def test_threads_make_another_library() -> None:
    """Modelo e headers entram na chave. `single` fica como antes."""
    single = libs_build.CacheKey("rv32i", "ilp32", "p", "g")
    posix = libs_build.CacheKey("rv32i", "ilp32", "p", "g", "a")
    other = libs_build.CacheKey("rv32i", "ilp32", "p", "g", "b")
    assert "posix" not in single.folder_name()
    assert "rv32i-ilp32-32-posix-" in posix.folder_name()
    assert posix.folder_name() != other.folder_name()


def test_a_cxx_project_of_freertos_gets_posix(tmp_path: Path) -> None:
    """Pede C++, o kernel, o `pthread.h` e o gerador."""
    pthread = _port(tmp_path)
    folders = [tmp_path / "kernel", pthread]
    config: dict[str, Any] = {"cxx": True, "libs_cache": "cache"}
    assert libs_build.pthread_include(tc(config), folders) == pthread
    assert libs_build.pthread_include(tc(config), [pthread]) is None
    assert libs_build.pthread_include(tc({"cxx": True}), folders) is None
    assert libs_build.pthread_include(tc({"libs_cache": "c"}), folders) is None
    single = {**config, "threads": "single"}
    assert libs_build.pthread_include(tc(single), folders) is None


def test_threads_asked_for_need_what_they_use(tmp_path: Path) -> None:
    """Pedir `posix` falha sem headers ou gerador."""
    pthread = _port(tmp_path)
    asked: dict[str, Any] = {"threads": "posix", "libs_cache": "cache"}
    assert libs_build.pthread_include(tc(asked), [pthread]) == pthread
    with pytest.raises(ValueError, match=r"pthread\.h"):
        libs_build.pthread_include(tc(asked), [tmp_path / "kernel"])
    with pytest.raises(ValueError, match="libs-build"):
        libs_build.pthread_include(tc({"threads": "posix"}), [pthread])
    with pytest.raises(ValueError, match="single or posix"):
        libs_build.pthread_include(tc({"threads": "win32"}), [pthread])


def test_the_compile_generates_the_posix_libstdcxx(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """Até uma variante da imagem é gerada, e só para C++."""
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
    toolchain = build_setup(cfg, tmp_path).toolchain
    assert toolchain.pthread_include == str(pthread)
    assert not library_flags(toolchain, "rv32i", "ilp32", False)
    flags = library_flags(toolchain, "rv32i", "ilp32", True)
    assert flags[0].startswith("-isystem")
    assert "-D_GLIBCXX_GTHREAD_USE_WEAK=0" in flags
    assert calls(builder.parent) == [f"rv32i ilp32 32 posix {pthread}"]


def test_the_command_builds_with_threads(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """`--threads posix` precisa dos headers e diz isso na resposta."""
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
    assert stop.value.code == 1
    assert "go together" in capfd.readouterr().out
    monkeypatch.setattr("sys.argv", [*argv, "--pthread-include", str(pthread)])
    with pytest.raises(SystemExit) as done:
        cli.main()
    assert done.value.code == 0
    data = json.loads(capfd.readouterr().out)["data"]
    assert data["threads"] == "posix"
    assert "-D_GLIBCXX_GTHREAD_USE_WEAK=0" in data["compile_flags"]


def test_threads_need_the_pthread_header(tmp_path: Path) -> None:
    """Uma pasta vazia ou inexistente não vira resumo de nada."""
    with pytest.raises(ValueError, match=r"no pthread\.h"):
        headers_digest(tmp_path / "missing")
