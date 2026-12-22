"""Testes do `build-libs` e das bibliotecas geradas sob demanda."""

import hashlib
import json
import threading
from dataclasses import replace
from pathlib import Path

import pytest
from libs_build_support import (
    CUSTOM_MARCH,
    GCC_COMMIT,
    IM_ARCH,
    PICOLIBC,
    calls,
    command_of,
    install_builder,
    install_image,
    write_folder,
)
from multilib_support import FakeToolchain
from support import (
    ISA,
    tc,
)

from riscv_tools import cli, libs_build, multilib
from riscv_tools.cli.toolchain import build_setup
from riscv_tools.compiler.build import abi_for
from riscv_tools.libs_build.integration import library_flags
from riscv_tools.libs_build.stamp import verify


@pytest.fixture(name="image")
def fake_image(tmp_path: Path) -> tuple[FakeToolchain, Path]:
    """Monta uma imagem falsa com a biblioteca padrão e `rv32im`."""
    fake = FakeToolchain(
        tmp_path / "toolchain", variants=["rv32im_zmmul/ilp32"]
    )
    fake.install()
    fake.libraries("rv32im_zmmul/ilp32", IM_ARCH)
    return fake, install_image(fake)


def _toolchain(fake: FakeToolchain) -> multilib.Toolchain:
    """Envolve o driver de mentira."""
    return multilib.Toolchain(fake.gcc, multilib.readelf_of(fake.gcc))


def test_the_key_drops_what_the_libraries_ignore() -> None:
    """`Zicsr` e `Zifencei` não fazem outra biblioteca."""
    assert libs_build.library_march("rv32im_zicsr") == "rv32im"
    assert (
        libs_build.library_march("rv32imc_zicsr2p0_zca_zifencei")
        == "rv32imc_zca"
    )
    assert libs_build.library_march("rv32i") == "rv32i"
    assert libs_build.library_march("rv32i_zihintntl") == "rv32i"
    assert (
        libs_build.library_march("rv32im_zicclsm_zimop_zicond_zmmul")
        == "rv32im_zicond_zmmul"
    )
    assert libs_build.library_march("rv32i_zcmop") == "rv32i_zca"
    assert libs_build.library_march("rv32i_zca_zcmop") == "rv32i_zca"
    assert libs_build.width_of("rv64gc") == 64
    with pytest.raises(libs_build.LibsBuildError, match="32 or 64"):
        libs_build.width_of("armv7")


def test_the_digest_follows_every_field() -> None:
    """Cada campo da chave muda a pasta."""
    key = libs_build.CacheKey("rv32im", "ilp32", "p", "g")
    other = [
        libs_build.CacheKey("rv32imc", "ilp32", "p", "g"),
        libs_build.CacheKey("rv32im", "ilp32e", "p", "g"),
        libs_build.CacheKey("rv64im", "lp64", "p", "g"),
        libs_build.CacheKey("rv32im", "ilp32", "q", "g"),
        libs_build.CacheKey("rv32im", "ilp32", "p", "h"),
    ]
    names = {item.folder_name() for item in [key, *other]}
    assert len(names) == 6
    assert key.folder_name() == key.folder_name()
    assert key.folder_name().startswith("rv32im-ilp32-32-")


def test_the_commits_come_from_the_tag_files(
    image: tuple[FakeToolchain, Path],
) -> None:
    """A 1ª linha de `.picolibc.tag` e de `.tag` chaveiam o cache."""
    fake, prefix = image
    assert libs_build.image_commits(prefix) == (PICOLIBC, GCC_COMMIT)
    assert libs_build.toolchain_prefix(fake.gcc) == prefix
    (prefix / ".tag").write_text("\n", "utf-8")
    with pytest.raises(libs_build.LibsBuildError, match="no commit"):
        libs_build.image_commits(prefix)
    (prefix / ".tag").unlink()
    with pytest.raises(libs_build.LibsBuildError, match=r"\.tag"):
        libs_build.image_commits(prefix)
    with pytest.raises(libs_build.LibsBuildError, match="not found"):
        libs_build.toolchain_prefix("no-such-gcc")


def test_a_variant_of_the_image_is_not_generated(
    image: tuple[FakeToolchain, Path],
) -> None:
    """A variante padrão e as listadas não precisam de nada."""
    fake, _ = image
    toolchain = _toolchain(fake)
    assert libs_build.is_prebuilt(toolchain, "rv32i", "ilp32")
    assert libs_build.is_prebuilt(toolchain, "rv32im", "ilp32")
    assert not libs_build.is_prebuilt(toolchain, CUSTOM_MARCH, "ilp32")


def test_a_listed_variant_without_files_is_generated(
    image: tuple[FakeToolchain, Path],
) -> None:
    """O GCC lista a variante, mas a imagem não trouxe os arquivos."""
    fake, _ = image
    (fake.root / "lib" / "rv32im_zmmul" / "ilp32" / "libstdc++.a").unlink()
    assert not libs_build.is_prebuilt(_toolchain(fake), "rv32im", "ilp32")


def test_a_variant_without_libgcc_is_generated(
    image: tuple[FakeToolchain, Path],
) -> None:
    """A imagem pode ter a `libc` de uma variante sem a `libgcc`."""
    fake, _ = image
    (fake.root / "lib" / "rv32im_zmmul" / "ilp32" / "libgcc.a").unlink()
    assert not libs_build.is_prebuilt(_toolchain(fake), "rv32im", "ilp32")


def test_the_root_libgcc_mark_changes_the_key(
    image: tuple[FakeToolchain, Path],
) -> None:
    """Uma pasta feita antes da marca não é reaproveitada."""
    _, prefix = image
    before = libs_build.key_of("rv32im", "ilp32", prefix)
    assert before == libs_build.CacheKey(
        "rv32im", "ilp32", PICOLIBC, GCC_COMMIT
    )
    (prefix / ".libgcc-root-only").touch()
    after = libs_build.key_of("rv32im", "ilp32", prefix)
    assert after.libgcc
    assert before.folder_name() != after.folder_name()


@pytest.mark.parametrize("name", ["libgcc.a", "crtbegin.o", "crtend.o"])
def test_the_folder_brings_what_the_image_lacks(
    tmp_path: Path, name: str
) -> None:
    """Só com a `libgcc` da raiz, a pasta tem a da variante."""
    old = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    new = replace(old, libgcc=True)
    write_folder(tmp_path, "rv32im", "ilp32", 32)
    assert not verify(tmp_path, old)
    for other in ("libgcc.a", "crtbegin.o", "crtend.o"):
        if other != name:
            (tmp_path / other).write_text("x\n", "utf-8")
    if name != "libgcc.a":
        _record_hash(tmp_path, "libgcc.a")
    assert verify(tmp_path, new) == [f"{name}: missing"]


def _record_hash(folder: Path, name: str) -> None:
    """Acrescenta ao carimbo o resumo de uma biblioteca."""
    path = folder / "stamp.json"
    stamp = json.loads(path.read_text("utf-8"))
    content = (folder / name).read_bytes()
    stamp["sha256"][name] = hashlib.sha256(content).hexdigest()
    path.write_text(json.dumps(stamp), "utf-8")


def _cache_and_builder(
    tmp_path: Path,
) -> tuple[libs_build.Cache, libs_build.Builder]:
    """Dá um cache novo e o `libs-build` de mentira, já prontos."""
    builder = install_builder(tmp_path / "bin")
    run = libs_build.run_builder(str(builder))
    return libs_build.Cache(tmp_path / "cache"), run


def test_a_new_variant_is_generated_once(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """O segundo pedido acha a pasta e não chama construtor algum."""
    fake, prefix = image
    cache, run = _cache_and_builder(tmp_path)
    request = libs_build.Request(CUSTOM_MARCH, "ilp32")
    first = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    second = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    assert first.folder is not None and first.folder.is_dir()
    assert second.folder == first.folder
    assert calls(tmp_path / "bin") == [f"{CUSTOM_MARCH} ilp32 32"]
    assert libs_build.link_flags(first) == [
        f"-B{first.folder}/",
        f"-L{first.folder}",
    ]
    assert libs_build.header_flags(first) == [
        f"-isystem{first.folder}/include"
    ]
    gdbinit = (tmp_path / "cache" / "gdbinit").read_text("utf-8")
    assert f"substitute-path ../../src {prefix}/libs-src" in gdbinit
    assert not verify(first.folder or tmp_path, first.key)


def test_an_image_variant_leaves_the_link_line_alone(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """Sem `-L`, sem pasta de cache e sem chamada."""
    fake, prefix = image
    builder = install_builder(tmp_path / "bin")
    cache = libs_build.Cache(tmp_path / "cache")
    found = libs_build.resolve(
        _toolchain(fake),
        prefix,
        libs_build.Request("rv32im_zicsr", "ilp32"),
        cache,
        libs_build.run_builder(str(builder)),
    )
    assert found.prebuilt
    assert found.key.march == "rv32im"
    assert not libs_build.link_flags(found)
    assert not calls(tmp_path / "bin")
    assert not (tmp_path / "cache").exists()


def test_a_failed_generation_leaves_nothing(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O erro leva o status e nenhuma pasta pela metade fica."""
    fake, prefix = image
    builder = install_builder(tmp_path / "bin")
    cache = libs_build.Cache(tmp_path / "cache")
    monkeypatch.setenv("LIBS_BUILD_FAIL", "1")
    with pytest.raises(libs_build.LibsBuildError, match="status 3"):
        libs_build.resolve(
            _toolchain(fake),
            prefix,
            libs_build.Request(CUSTOM_MARCH, "ilp32"),
            cache,
            libs_build.run_builder(str(builder)),
        )
    left = [p for p in (tmp_path / "cache").iterdir() if p.suffix != ".lock"]
    assert not left


def test_a_damaged_folder_is_generated_again(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """Uma biblioteca com hash diferente do carimbo é substituída."""
    fake, prefix = image
    builder = install_builder(tmp_path / "bin")
    cache = libs_build.Cache(tmp_path / "cache")
    run = libs_build.run_builder(str(builder))
    request = libs_build.Request(CUSTOM_MARCH, "ilp32")
    first = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    folder = first.folder or tmp_path
    (folder / "libc.a").write_text("tampered", "utf-8")
    assert "differs" in " ".join(verify(folder, first.key))
    libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    assert len(calls(tmp_path / "bin")) == 2
    assert not verify(folder, first.key)


def test_a_stamp_of_another_key_is_refused(tmp_path: Path) -> None:
    """Os commits do carimbo têm de ser os da imagem."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    cache = libs_build.Cache(tmp_path)
    write_folder(tmp_path / "scratch", "rv32im", "ilp32", 32)
    assert (
        cache.publish(
            key.folder_name(),
            tmp_path / "scratch",
            lambda folder: verify(folder, key),
        )
    ) == cache.folder_of(key.folder_name())
    old = libs_build.CacheKey("rv32im", "ilp32", "old", GCC_COMMIT)
    write_folder(tmp_path / "again", "rv32im", "ilp32", 32)
    with pytest.raises(libs_build.LibsBuildError, match="picolibc_commit"):
        cache.publish(
            old.folder_name(),
            tmp_path / "again",
            lambda folder: verify(folder, old),
        )
    assert libs_build.find(cache, old) is None


def test_a_missing_library_is_refused(tmp_path: Path) -> None:
    """Uma pasta sem `libstdc++.a` não é um resultado."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    write_folder(tmp_path / "out", "rv32im", "ilp32", 32)
    (tmp_path / "out" / "libstdc++.a").unlink()
    assert "libstdc++.a" in " ".join(verify(tmp_path / "out", key))
    (tmp_path / "out" / "stamp.json").write_text("[]", "utf-8")
    assert "not a JSON mapping" in " ".join(verify(tmp_path / "out", key))


def test_two_requests_at_once_generate_once(tmp_path: Path) -> None:
    """O segundo espera o lock e acha a pasta."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    cache = libs_build.Cache(tmp_path / "cache")
    count: list[int] = []
    gate = threading.Event()

    def build(out: Path) -> None:
        """Espera um pouco, como um build real, e grava a pasta."""
        count.append(1)
        gate.wait(0.3)
        write_folder(out, key.march, key.mabi, key.width)

    found: list[Path] = []
    threads = [
        threading.Thread(
            target=lambda: found.append(
                libs_build.ensure(
                    cache,
                    key.folder_name(),
                    lambda folder: verify(folder, key),
                    build,
                )
            )
        )
        for _ in range(4)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(count) == 1
    assert len(set(found)) == 1


def test_the_compile_flags_follow_the_cache(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """`toolchain.libs_cache` acrescenta o `-L`. Sem ele, nada."""
    fake, _ = image
    builder = install_builder(tmp_path / "bin")
    config = {"gcc": fake.gcc, "libs_build": str(builder)}
    assert not library_flags(tc(config), CUSTOM_MARCH, "ilp32", False)
    config["libs_cache"] = str(tmp_path / "cache")
    flags = library_flags(tc(config), CUSTOM_MARCH, "ilp32", False)
    start = f"{tmp_path / 'cache'}/{CUSTOM_MARCH}-ilp32"
    assert flags[0].startswith(f"-B{start}") and flags[1].startswith("-L")
    cxx = library_flags(tc(config), CUSTOM_MARCH, "ilp32", True)
    assert cxx[0].startswith(f"-isystem{start}")
    assert cxx[1:] == flags
    assert not library_flags(tc(config), "rv32im", "ilp32", False)
    assert abi_for("rv32im") == "ilp32"


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str]:
    """Roda a CLI e dá o status de saída e o que ela imprimiu."""
    monkeypatch.setattr("sys.argv", ["riscv-tools", *args])
    code: int | str | None = None
    try:
        cli.main()
    except SystemExit as stop:
        code = stop.code
    out = capfd.readouterr().out
    if isinstance(code, str):
        return 1, out + code
    return code or 0, out


def test_the_command_generates_and_prints_the_flags(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Texto, `--print-flags`, `--dry-run` e `--json` concordam."""
    fake, _ = image
    builder = install_builder(tmp_path / "bin")
    base = command_of(fake.gcc, tmp_path, builder, CUSTOM_MARCH)
    status, out = _run(monkeypatch, capfd, *base, "--dry-run")
    assert status == 0
    assert "it has to be generated" in out
    assert not calls(tmp_path / "bin")
    status, out = _run(monkeypatch, capfd, *base)
    assert status == 0
    assert f"{CUSTOM_MARCH}/ilp32: {tmp_path / 'cache'}" in out
    status, out = _run(monkeypatch, capfd, *base, "--print-flags")
    assert out.startswith(f"-isystem{tmp_path / 'cache'}/")
    status, out = _run(monkeypatch, capfd, *base, "--json")
    document = json.loads(out)
    assert document["ok"] is True
    assert document["data"]["source"] == "cache"
    assert document["data"]["picolibc_commit"] == PICOLIBC
    assert len(calls(tmp_path / "bin")) == 1


def test_the_command_uses_the_image_when_it_can(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Uma variante da imagem não imprime flags nem gera nada."""
    fake, _ = image
    builder = install_builder(tmp_path / "bin")
    status, out = _run(
        monkeypatch,
        capfd,
        "build-libs",
        "--gcc",
        fake.gcc,
        "--cache",
        str(tmp_path / "cache"),
        "--libs-build",
        str(builder),
        "--march",
        "rv32im",
        "--mabi",
        "ilp32",
    )
    assert status == 0
    assert "rv32im/ilp32: the image" in out
    assert not calls(tmp_path / "bin")


def test_the_command_needs_one_request(
    image: tuple[FakeToolchain, Path],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """Nenhum pedido, ou meio pedido, é erro de uso."""
    fake, _ = image
    status, out = _run(monkeypatch, capfd, "build-libs", "--gcc", fake.gcc)
    assert status == 1
    assert "give one of" in out
    status, out = _run(
        monkeypatch, capfd, "build-libs", "--gcc", fake.gcc, "--march", "rv32i"
    )
    assert status == 1
    assert "go together" in out


def test_a_hint_does_not_ask_for_a_new_library(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """`rv32i_zihintntl` usa a biblioteca padrão da imagem."""
    fake, prefix = image
    cache, run = _cache_and_builder(tmp_path)
    found = libs_build.resolve(
        _toolchain(fake),
        prefix,
        libs_build.Request("rv32i_zihintntl", "ilp32"),
        cache,
        run,
    )
    assert found.prebuilt
    assert not calls(tmp_path / "bin")


@pytest.mark.parametrize("folders", [(), ("gcc", "picolibc")])
def test_the_compile_cache_needs_the_generator_and_its_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    folders: tuple[str, ...],
) -> None:
    """Imagem com `libs-build` e sem `libs-src` fica com as próprias."""
    builder = install_builder(tmp_path / "bin")
    for name in folders:
        (tmp_path / "libs-src" / name).mkdir(parents=True)
    monkeypatch.setenv("LIBS_SRC", str(tmp_path / "libs-src"))
    cfg = {
        "toolchain": {"gcc": "gcc", "libs_build": str(builder)},
        "isa": ISA,
        "quartus": {"default_timeout_seconds": 5.0},
        "paths": {"include_dir": "include"},
    }
    setup = build_setup(cfg, tmp_path)
    assert setup.toolchain.libs_cache == (
        str(tmp_path / "build" / "libs") if folders else None
    )


def test_the_sources_are_looked_for_beside_the_compiler(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sem `LIBS_SRC`, eles ficam na pasta da toolchain."""
    fake, prefix = image
    builder = str(install_builder(tmp_path / "bin"))
    monkeypatch.delenv("LIBS_SRC", raising=False)
    monkeypatch.delenv("LIBS_PREFIX", raising=False)
    assert not libs_build.generator_available(builder, fake.gcc)
    for name in ("gcc", "picolibc"):
        (prefix / "libs-src" / name).mkdir(parents=True)
    assert libs_build.generator_available(builder, fake.gcc)
    assert not libs_build.generator_available(builder, "no-such-gcc")
    assert not libs_build.generator_available("no-such-build", fake.gcc)


def test_a_library_without_a_hash_is_refused(tmp_path: Path) -> None:
    """Sem resumo no carimbo o conteúdo não é conferido."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    write_folder(tmp_path / "out", "rv32im", "ilp32", 32)
    path = tmp_path / "out" / "stamp.json"
    stamp = json.loads(path.read_text("utf-8"))
    del stamp["sha256"]["libc.a"]
    path.write_text(json.dumps(stamp), "utf-8")
    problems = " ".join(verify(tmp_path / "out", key))
    assert "libc.a: the stamp has no hash" in problems


def test_the_libgcc_on_demand_needs_its_sources(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Na imagem só com a libgcc padrão, o `gcc-support` é preciso."""
    fake, prefix = image
    builder = str(install_builder(tmp_path / "bin"))
    monkeypatch.delenv("LIBS_SRC", raising=False)
    monkeypatch.delenv("LIBS_PREFIX", raising=False)
    for name in ("gcc", "picolibc"):
        (prefix / "libs-src" / name).mkdir(parents=True)
    (prefix / ".libgcc-root-only").write_text("", "utf-8")
    assert not libs_build.generator_available(builder, fake.gcc)
    (prefix / "libs-src" / "gcc-support").mkdir()
    assert libs_build.generator_available(builder, fake.gcc)


def test_a_changed_generator_makes_another_library(tmp_path: Path) -> None:
    """O resumo do `--digest` entra na chave. Sem ele, como antes."""
    fake = FakeToolchain(tmp_path / "toolchain", variants=[])
    fake.install()
    prefix = install_image(fake)
    builder = install_builder(tmp_path / "bin")
    program = str(builder)
    old = libs_build.key_of(CUSTOM_MARCH, "ilp32", prefix)
    assert (
        libs_build.key_of(CUSTOM_MARCH, "ilp32", prefix, generator=program)
        == old
    )
    request = libs_build.Request(CUSTOM_MARCH, "ilp32", generator=program)
    cache = libs_build.Cache(tmp_path / "cache")
    run = libs_build.run_builder(program)
    folders: list[Path | None] = []
    for digest in ("a" * 64, "a" * 64, "b" * 64):
        (builder.parent / "digest.txt").write_text(f"{digest}\n", "utf-8")
        found = libs_build.resolve(
            _toolchain(fake), prefix, request, cache, run
        )
        folders.append(found.folder)
    assert folders[0] == folders[1]
    assert folders[1] != folders[2]
    assert len(calls(builder.parent)) == 2
