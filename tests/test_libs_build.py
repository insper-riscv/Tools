"""Tests for `build-libs` and the libraries generated on demand."""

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
    check,
    check_equal,
    check_false,
    check_in,
    check_is,
)

from riscv_tools import cli, libs_build, multilib
from riscv_tools.cli.toolchain import build_setup
from riscv_tools.compiler.build import abi_for
from riscv_tools.libs_build.integration import library_flags
from riscv_tools.libs_build.stamp import verify


@pytest.fixture(name="image")
def fake_image(tmp_path: Path) -> tuple[FakeToolchain, Path]:
    """Make a fake image that has the default library and `rv32im`."""
    fake = FakeToolchain(
        tmp_path / "toolchain", variants=["rv32im_zmmul/ilp32"]
    )
    fake.install()
    fake.libraries("rv32im_zmmul/ilp32", IM_ARCH)
    return fake, install_image(fake)


def _toolchain(fake: FakeToolchain) -> multilib.Toolchain:
    """Wrap the fake driver."""
    return multilib.Toolchain(fake.gcc, multilib.readelf_of(fake.gcc))


def test_the_key_drops_what_the_libraries_ignore() -> None:
    """`Zicsr` and `Zifencei` do not make another library."""
    check_equal(libs_build.library_march("rv32im_zicsr"), "rv32im")
    check_equal(
        libs_build.library_march("rv32imc_zicsr2p0_zca_zifencei"),
        "rv32imc_zca",
    )
    check_equal(libs_build.library_march("rv32i"), "rv32i")
    check_equal(libs_build.library_march("rv32i_zihintntl"), "rv32i")
    check_equal(
        libs_build.library_march("rv32im_zicclsm_zimop_zicond_zmmul"),
        "rv32im_zicond_zmmul",
    )
    check_equal(libs_build.library_march("rv32i_zcmop"), "rv32i_zca")
    check_equal(libs_build.library_march("rv32i_zca_zcmop"), "rv32i_zca")
    check_equal(libs_build.width_of("rv64gc"), 64)
    with pytest.raises(libs_build.LibsBuildError, match="32 or 64"):
        libs_build.width_of("armv7")


def test_the_digest_follows_every_field() -> None:
    """Each field of the key changes the folder."""
    key = libs_build.CacheKey("rv32im", "ilp32", "p", "g")
    other = [
        libs_build.CacheKey("rv32imc", "ilp32", "p", "g"),
        libs_build.CacheKey("rv32im", "ilp32e", "p", "g"),
        libs_build.CacheKey("rv64im", "lp64", "p", "g"),
        libs_build.CacheKey("rv32im", "ilp32", "q", "g"),
        libs_build.CacheKey("rv32im", "ilp32", "p", "h"),
    ]
    names = {item.folder_name() for item in [key, *other]}
    check_equal(len(names), 6)
    check_equal(key.folder_name(), key.folder_name())
    check(key.folder_name().startswith("rv32im-ilp32-32-"))


def test_the_commits_come_from_the_tag_files(
    image: tuple[FakeToolchain, Path],
) -> None:
    """The first line of `.picolibc.tag` and of `.tag` key the cache."""
    fake, prefix = image
    check_equal(libs_build.image_commits(prefix), (PICOLIBC, GCC_COMMIT))
    check_equal(libs_build.toolchain_prefix(fake.gcc), prefix)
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
    """The default variant and the listed ones need nothing."""
    fake, _ = image
    toolchain = _toolchain(fake)
    check(libs_build.is_prebuilt(toolchain, "rv32i", "ilp32"))
    check(libs_build.is_prebuilt(toolchain, "rv32im", "ilp32"))
    check_false(libs_build.is_prebuilt(toolchain, CUSTOM_MARCH, "ilp32"))


def test_a_listed_variant_without_files_is_generated(
    image: tuple[FakeToolchain, Path],
) -> None:
    """The GCC lists the variant, but the image left its files out."""
    fake, _ = image
    (fake.root / "lib" / "rv32im_zmmul" / "ilp32" / "libstdc++.a").unlink()
    check_false(libs_build.is_prebuilt(_toolchain(fake), "rv32im", "ilp32"))


def test_a_variant_without_libgcc_is_generated(
    image: tuple[FakeToolchain, Path],
) -> None:
    """The image may keep a variant's `libc` and not its `libgcc`."""
    fake, _ = image
    (fake.root / "lib" / "rv32im_zmmul" / "ilp32" / "libgcc.a").unlink()
    check_false(libs_build.is_prebuilt(_toolchain(fake), "rv32im", "ilp32"))


def test_the_root_libgcc_mark_changes_the_key(
    image: tuple[FakeToolchain, Path],
) -> None:
    """A folder made before the mark is not reused."""
    _, prefix = image
    before = libs_build.key_of("rv32im", "ilp32", prefix)
    check_equal(
        before,
        libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT),
    )
    (prefix / ".libgcc-root-only").touch()
    after = libs_build.key_of("rv32im", "ilp32", prefix)
    check(after.libgcc)
    check(before.folder_name() != after.folder_name())


@pytest.mark.parametrize("name", ["libgcc.a", "crtbegin.o", "crtend.o"])
def test_the_folder_brings_what_the_image_lacks(
    tmp_path: Path, name: str
) -> None:
    """With the root `libgcc` only, the folder has the variant's."""
    old = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    new = replace(old, libgcc=True)
    write_folder(tmp_path, "rv32im", "ilp32", 32)
    check_equal(verify(tmp_path, old), [])
    for other in ("libgcc.a", "crtbegin.o", "crtend.o"):
        if other != name:
            (tmp_path / other).write_text("x\n", "utf-8")
    if name != "libgcc.a":
        _record_hash(tmp_path, "libgcc.a")
    check_equal(verify(tmp_path, new), [f"{name}: missing"])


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
    """Give a new cache and the fake `libs-build`, ready to run."""
    builder = install_builder(tmp_path / "bin")
    run = libs_build.run_builder(str(builder))
    return libs_build.Cache(tmp_path / "cache"), run


def test_a_new_variant_is_generated_once(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """The second request finds the folder and calls no builder."""
    fake, prefix = image
    cache, run = _cache_and_builder(tmp_path)
    request = libs_build.Request(CUSTOM_MARCH, "ilp32")
    first = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    second = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    check(first.folder is not None and first.folder.is_dir())
    check_equal(second.folder, first.folder)
    check_equal(calls(tmp_path / "bin"), [f"{CUSTOM_MARCH} ilp32 32"])
    check_equal(
        libs_build.link_flags(first),
        [f"-B{first.folder}/", f"-L{first.folder}"],
    )
    check_equal(
        libs_build.header_flags(first),
        [f"-isystem{first.folder}/include"],
    )
    gdbinit = (tmp_path / "cache" / "gdbinit").read_text("utf-8")
    check_in(f"substitute-path ../../src {prefix}/libs-src", gdbinit)
    check_equal(verify(first.folder or tmp_path, first.key), [])


def test_an_image_variant_leaves_the_link_line_alone(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """No `-L`, no cache folder, no call."""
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
    check(found.prebuilt)
    check_equal(found.key.march, "rv32im")
    check_equal(libs_build.link_flags(found), [])
    check_equal(calls(tmp_path / "bin"), [])
    check_false((tmp_path / "cache").exists())


def test_a_failed_generation_leaves_nothing(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error carries the status and no half-built folder is kept."""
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
    check_equal(left, [])


def test_a_damaged_folder_is_generated_again(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """A library with another hash than the stamp's is replaced."""
    fake, prefix = image
    builder = install_builder(tmp_path / "bin")
    cache = libs_build.Cache(tmp_path / "cache")
    run = libs_build.run_builder(str(builder))
    request = libs_build.Request(CUSTOM_MARCH, "ilp32")
    first = libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    folder = first.folder or tmp_path
    (folder / "libc.a").write_text("tampered", "utf-8")
    check_in("differs", " ".join(verify(folder, first.key)))
    libs_build.resolve(_toolchain(fake), prefix, request, cache, run)
    check_equal(len(calls(tmp_path / "bin")), 2)
    check_equal(verify(folder, first.key), [])


def test_a_stamp_of_another_key_is_refused(tmp_path: Path) -> None:
    """The commits of the stamp must be the ones of the image."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    cache = libs_build.Cache(tmp_path)
    write_folder(tmp_path / "scratch", "rv32im", "ilp32", 32)
    check_equal(
        cache.publish(
            key.folder_name(),
            tmp_path / "scratch",
            lambda folder: verify(folder, key),
        ),
        cache.folder_of(key.folder_name()),
    )
    old = libs_build.CacheKey("rv32im", "ilp32", "old", GCC_COMMIT)
    write_folder(tmp_path / "again", "rv32im", "ilp32", 32)
    with pytest.raises(libs_build.LibsBuildError, match="picolibc_commit"):
        cache.publish(
            old.folder_name(),
            tmp_path / "again",
            lambda folder: verify(folder, old),
        )
    check_is(libs_build.find(cache, old), None)


def test_a_missing_library_is_refused(tmp_path: Path) -> None:
    """A folder without `libstdc++.a` is not a result."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    write_folder(tmp_path / "out", "rv32im", "ilp32", 32)
    (tmp_path / "out" / "libstdc++.a").unlink()
    check_in("libstdc++.a", " ".join(verify(tmp_path / "out", key)))
    (tmp_path / "out" / "stamp.json").write_text("[]", "utf-8")
    check_in("not a JSON mapping", " ".join(verify(tmp_path / "out", key)))


def test_two_requests_at_once_generate_once(tmp_path: Path) -> None:
    """The second waits for the lock and finds the folder."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    cache = libs_build.Cache(tmp_path / "cache")
    count: list[int] = []
    gate = threading.Event()

    def build(out: Path) -> None:
        """Wait a little, as a real build does, and write the folder."""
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
    check_equal(len(count), 1)
    check_equal(len(set(found)), 1)


def test_the_compile_flags_follow_the_cache(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """`toolchain.libs_cache` adds the `-L`; without it, nothing."""
    fake, _ = image
    builder = install_builder(tmp_path / "bin")
    config = {"gcc": fake.gcc, "libs_build": str(builder)}
    check_equal(library_flags(config, CUSTOM_MARCH, "ilp32", False), [])
    config["libs_cache"] = str(tmp_path / "cache")
    flags = library_flags(config, CUSTOM_MARCH, "ilp32", False)
    start = f"{tmp_path / 'cache'}/{CUSTOM_MARCH}-ilp32"
    check(flags[0].startswith(f"-B{start}") and flags[1].startswith("-L"))
    cxx = library_flags(config, CUSTOM_MARCH, "ilp32", True)
    check(cxx[0].startswith(f"-isystem{start}"))
    check_equal(cxx[1:], flags)
    check_equal(library_flags(config, "rv32im", "ilp32", False), [])
    check_equal(abi_for("rv32im"), "ilp32")


def _run(
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    *args: str,
) -> tuple[int, str]:
    """Run the CLI; give the exit status and what it printed."""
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
    """Text, `--print-flags`, `--dry-run` and `--json` agree."""
    fake, _ = image
    builder = install_builder(tmp_path / "bin")
    base = command_of(fake.gcc, tmp_path, builder, CUSTOM_MARCH)
    status, out = _run(monkeypatch, capfd, *base, "--dry-run")
    check_equal(status, 0)
    check_in("it has to be generated", out)
    check_equal(calls(tmp_path / "bin"), [])
    status, out = _run(monkeypatch, capfd, *base)
    check_equal(status, 0)
    check_in(f"{CUSTOM_MARCH}/ilp32: {tmp_path / 'cache'}", out)
    status, out = _run(monkeypatch, capfd, *base, "--print-flags")
    check(out.startswith(f"-isystem{tmp_path / 'cache'}/"))
    status, out = _run(monkeypatch, capfd, *base, "--json")
    document = json.loads(out)
    check_equal(document["ok"], True)
    check_equal(document["data"]["source"], "cache")
    check_equal(document["data"]["picolibc_commit"], PICOLIBC)
    check_equal(len(calls(tmp_path / "bin")), 1)


def test_the_command_uses_the_image_when_it_can(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """An image variant prints no flags and generates nothing."""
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
    check_equal(status, 0)
    check_in("rv32im/ilp32: the image", out)
    check_equal(calls(tmp_path / "bin"), [])


def test_the_command_needs_one_request(
    image: tuple[FakeToolchain, Path],
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    """No request, or half of one, is a usage error."""
    fake, _ = image
    status, out = _run(monkeypatch, capfd, "build-libs", "--gcc", fake.gcc)
    check_equal(status, 1)
    check_in("give one of", out)
    status, out = _run(
        monkeypatch, capfd, "build-libs", "--gcc", fake.gcc, "--march", "rv32i"
    )
    check_equal(status, 1)
    check_in("go together", out)


def test_a_hint_does_not_ask_for_a_new_library(
    image: tuple[FakeToolchain, Path], tmp_path: Path
) -> None:
    """`rv32i_zihintntl` uses the default library of the image."""
    fake, prefix = image
    cache, run = _cache_and_builder(tmp_path)
    found = libs_build.resolve(
        _toolchain(fake),
        prefix,
        libs_build.Request("rv32i_zihintntl", "ilp32"),
        cache,
        run,
    )
    check(found.prebuilt)
    check_equal(calls(tmp_path / "bin"), [])


@pytest.mark.parametrize("folders", [(), ("gcc", "picolibc")])
def test_the_compile_cache_needs_the_generator_and_its_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    folders: tuple[str, ...],
) -> None:
    """An image with `libs-build` and no `libs-src` keeps to its own."""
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
    check_equal(
        setup.toolchain_cfg["libs_cache"],
        str(tmp_path / "build" / "libs") if folders else None,
    )


def test_the_sources_are_looked_for_beside_the_compiler(
    image: tuple[FakeToolchain, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Without `LIBS_SRC`, they are under the toolchain folder."""
    fake, prefix = image
    builder = str(install_builder(tmp_path / "bin"))
    monkeypatch.delenv("LIBS_SRC", raising=False)
    monkeypatch.delenv("LIBS_PREFIX", raising=False)
    check_false(libs_build.generator_available(builder, fake.gcc))
    for name in ("gcc", "picolibc"):
        (prefix / "libs-src" / name).mkdir(parents=True)
    check(libs_build.generator_available(builder, fake.gcc))
    check_false(libs_build.generator_available(builder, "no-such-gcc"))
    check_false(libs_build.generator_available("no-such-build", fake.gcc))


def test_a_library_without_a_hash_is_refused(tmp_path: Path) -> None:
    """Sem resumo no carimbo o conteúdo não é conferido."""
    key = libs_build.CacheKey("rv32im", "ilp32", PICOLIBC, GCC_COMMIT)
    write_folder(tmp_path / "out", "rv32im", "ilp32", 32)
    path = tmp_path / "out" / "stamp.json"
    stamp = json.loads(path.read_text("utf-8"))
    del stamp["sha256"]["libc.a"]
    path.write_text(json.dumps(stamp), "utf-8")
    problems = " ".join(verify(tmp_path / "out", key))
    check_in("libc.a: the stamp has no hash", problems)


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
    check_false(libs_build.generator_available(builder, fake.gcc))
    (prefix / "libs-src" / "gcc-support").mkdir()
    check(libs_build.generator_available(builder, fake.gcc))


def test_a_changed_generator_makes_another_library(tmp_path: Path) -> None:
    """The digest of `--digest` is in the key; without it, as before."""
    fake = FakeToolchain(tmp_path / "toolchain", variants=[])
    fake.install()
    prefix = install_image(fake)
    builder = install_builder(tmp_path / "bin")
    program = str(builder)
    old = libs_build.key_of(CUSTOM_MARCH, "ilp32", prefix)
    check_equal(
        libs_build.key_of(CUSTOM_MARCH, "ilp32", prefix, generator=program),
        old,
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
    check_equal(folders[0], folders[1])
    check(folders[1] != folders[2])
    check_equal(len(calls(builder.parent)), 2)
