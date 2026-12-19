"""Build `core` and `alloc` with `cargo -Zbuild-std`, once a core."""

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path
from subprocess import PIPE
from typing import Any, cast

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.generate import ensure
from riscv_tools.libs_build.key import LibsBuildError, library_march
from riscv_tools.libs_build.rust_target import RustTarget, target_for
from riscv_tools.process import (
    NO_LIMIT,
    QUICK,
    allow_only,
    clean_environment,
    run_tool,
)

STAMP = "rust.json"
_MANIFEST = """[package]
name = "rv32-build-std"
version = "0.0.0"
edition = "2024"

[lib]
path = "lib.rs"

[profile.release]
opt-level = "s"
debug = 2
strip = false
panic = "abort"
incremental = false

[workspace]
"""
_LIBRARY = "#![no_std]\nextern crate alloc;\n"
_DUMMY = "librv32_build_std"


@dataclass(frozen=True)
class RustTools:
    """The `rustc` and the `cargo` that build the libraries.

    Parameters
    ----------
    rustc : str
        The compiler.
    cargo : str
        The package manager.
    """

    rustc: str = "rustc"
    cargo: str = "cargo"

    def ask(self, args: list[str]) -> str:
        """Run the `rustc` and give what it prints.

        Parameters
        ----------
        args : list of str
            The arguments.

        Returns
        -------
        str
            The standard output.

        Raises
        ------
        LibsBuildError
            The `rustc` fails.
        """
        done = run_tool(
            [self.rustc, *args],
            check=False,
            capture_output=True,
            text=True,
            allowed=allow_only(self.rustc),
            timeout=QUICK,
        )
        if done.returncode:
            raise LibsBuildError(f"{self.rustc}: {done.stderr.strip()}")
        return str(done.stdout)

    def identity(self) -> str:
        """Name the version of the `rustc`.

        Returns
        -------
        str
            The release and the commit, such as `1.100.1-20ddd0171...`.
        """
        fields = dict(
            line.split(": ", 1)
            for line in self.ask(["-vV"]).splitlines()
            if ": " in line
        )
        return f"{fields.get('release')}-{fields.get('commit-hash')}"

    def features(self) -> frozenset[str]:
        """List the target features the `rustc` knows for RISC-V.

        Returns
        -------
        frozenset of str
            The names.
        """
        listed = self.ask(
            [
                "--print",
                "target-features",
                "--target",
                "riscv32i-unknown-none-elf",
            ]
        )
        return frozenset(
            line.split()[0]
            for line in listed.splitlines()
            if line.startswith("    ") and line.split()
        )


@dataclass(frozen=True)
class RustKey:
    """What decides the content of the libraries of Rust.

    Parameters
    ----------
    rustc : str
        The release and commit of the compiler.
    target : RustTarget
        The target and the features.
    """

    rustc: str
    target: RustTarget

    def folder_name(self) -> str:
        """Name the folder of the key in the cache.

        Returns
        -------
        str
            `rust-<target>-<digest>`.
        """
        text = json.dumps(asdict(self), sort_keys=True)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        return f"rust-{self.target.name}-{digest}"


@dataclass(frozen=True)
class RustLibraries:
    """Where the `core` and `alloc` of a core are and how to use them.

    Parameters
    ----------
    key : RustKey
        The key.
    folder : Path or None
        The cache folder; None in a dry run that found nothing.
    """

    key: RustKey
    folder: Path | None

    @property
    def sysroot(self) -> Path | None:
        """Give the `--sysroot` of the libraries.

        Returns
        -------
        Path or None
            The folder, or None when nothing was generated.
        """
        return None if self.folder is None else self.folder / "sysroot"

    @property
    def target(self) -> str:
        """Give the `--target` value.

        Returns
        -------
        str
            The triple, or the path of the specification file.
        """
        if self.key.target.spec and self.folder is not None:
            return str(self.folder / f"{self.key.target.name}.json")
        return self.key.target.name

    def rustflags(self) -> list[str]:
        """Write the `RUSTFLAGS` of a program of the core.

        Returns
        -------
        list of str
            `--sysroot` and the target features; empty when nothing was
            generated.
        """
        if self.sysroot is None:
            return []
        features = self.key.target.features
        return [f"--sysroot={self.sysroot}"] + (
            [f"-Ctarget-feature={features}"] if features else []
        )

    def cargo_flags(self) -> list[str]:
        """Give the `cargo` options a custom target needs.

        Returns
        -------
        list of str
            `-Zjson-target-spec` for a specification file.
        """
        return ["-Zjson-target-spec"] if self.key.target.spec else []


def _sha256(path: Path) -> str:
    """Hash a file.

    Parameters
    ----------
    path : Path
        The file.

    Returns
    -------
    str
        The SHA-256, in hexadecimal.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rlibs(folder: Path, name: str) -> Path:
    """Name the library folder of a target inside a generated folder.

    Parameters
    ----------
    folder : Path
        The generated folder.
    name : str
        The target name.

    Returns
    -------
    Path
        `sysroot/lib/rustlib/<target>/lib`.
    """
    return folder / "sysroot" / "lib" / "rustlib" / name / "lib"


def verify(folder: Path, key: RustKey) -> list[str]:
    """Check a folder of Rust libraries against the key it should have.

    Parameters
    ----------
    folder : Path
        The folder.
    key : RustKey
        The key expected.

    Returns
    -------
    list of str
        The problems found; empty when the folder is the one of the key.
    """
    try:
        stamp: Any = json.loads((folder / STAMP).read_text("utf-8"))
        recorded_hashes: object = stamp["sha256"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return [f"{STAMP}: {error}"]
    if not isinstance(recorded_hashes, dict):
        return [f"{STAMP}: sha256 is not a mapping"]
    hashes = cast("dict[str, str]", recorded_hashes)
    problems = [] if stamp.get("key") == key.folder_name() else ["key"]
    library = _rlibs(folder, key.target.name)
    if not any(name.startswith("libcore-") for name in hashes):
        problems.append("libcore: missing")
    problems += [
        f"{name}: missing or changed"
        for name, recorded in hashes.items()
        if not (library / name).is_file()
        or _sha256(library / name) != recorded
    ]
    if key.target.spec:
        spec = folder / f"{key.target.name}.json"
        if not spec.is_file() or spec.read_bytes() != key.target.spec.encode():
            problems.append(f"{spec.name}: missing or changed")
    return problems


def _environment(target: RustTarget) -> dict[str, str]:
    """Build the environment of the `cargo` of a build of `core`.

    Parameters
    ----------
    target : RustTarget
        The target.

    Returns
    -------
    dict of str to str
        The one of the process with `RUSTC_BOOTSTRAP` and the flags.
    """
    env = clean_environment()
    env.pop("CARGO_ENCODED_RUSTFLAGS", None)
    flags = ["-Cembed-bitcode=yes"]
    if target.features:
        flags.append(f"-Ctarget-feature={target.features}")
    env["RUSTFLAGS"] = " ".join(flags)
    env["RUSTC_BOOTSTRAP"] = "1"
    return env


def build(tools: RustTools, key: RustKey, out: Path) -> None:
    """Build `core` and `alloc` of a key into a folder.

    Parameters
    ----------
    tools : RustTools
        The compiler and the `cargo`.
    key : RustKey
        The key.
    out : Path
        The folder, which gets `sysroot` and `rust.json`.

    Raises
    ------
    LibsBuildError
        The `cargo` fails or leaves no `libcore`.
    """
    work = out / "work"
    work.mkdir()
    (work / "Cargo.toml").write_text(_MANIFEST, "utf-8")
    (work / "lib.rs").write_text(_LIBRARY, "utf-8")
    target = key.target.name
    spec_flags: list[str] = []
    if key.target.spec:
        path = out / f"{target}.json"
        path.write_text(key.target.spec, "utf-8")
        target, spec_flags = str(path), ["-Zjson-target-spec"]
    done = run_tool(
        [
            tools.cargo,
            "build",
            "--release",
            "--message-format=json-render-diagnostics",
            *spec_flags,
            "-Zbuild-std=core,alloc",
            "--target",
            target,
            "--target-dir",
            work / "target",
        ],
        cwd=work,
        env=_environment(key.target),
        check=False,
        stdout=PIPE,
        text=True,
        allowed=allow_only(tools.cargo),
        timeout=NO_LIMIT,
    )
    if done.returncode:
        raise LibsBuildError(
            f"{tools.cargo} failed with status {done.returncode} for "
            f"{key.target.name}"
        )
    _collect(_artifacts(str(done.stdout)), key, out)
    shutil.rmtree(work)


def _artifacts(messages: str) -> list[Path]:
    """List the libraries that the messages of `cargo` report.

    Where `cargo` puts them changes between releases, so they are read
    from what it says and not looked for in the target folder.

    Parameters
    ----------
    messages : str
        The output of `--message-format=json`.

    Returns
    -------
    list of Path
        The `.rlib` files, but the one of the empty crate.
    """
    found: list[Path] = []
    for line in messages.splitlines():
        if not line.startswith("{"):
            continue
        message: Any = json.loads(line)
        if message.get("reason") != "compiler-artifact":
            continue
        found += [
            Path(name)
            for name in message["filenames"]
            if name.endswith(".rlib")
            and not Path(name).name.startswith(_DUMMY)
        ]
    return sorted(found)


def _collect(libraries: list[Path], key: RustKey, out: Path) -> None:
    """Copy the libraries of `cargo` to the sysroot and write the stamp.

    Parameters
    ----------
    libraries : list of Path
        The libraries `cargo` built.
    key : RustKey
        The key.
    out : Path
        The folder of the key.
    """
    library = _rlibs(out, key.target.name)
    library.mkdir(parents=True)
    hashes: dict[str, str] = {}
    for path in libraries:
        shutil.copy2(path, library / path.name)
        hashes[path.name] = _sha256(path)
    stamp = {
        "key": key.folder_name(),
        "rustc": key.rustc,
        "target": key.target.name,
        "features": key.target.features,
        "sha256": hashes,
    }
    (out / STAMP).write_text(json.dumps(stamp, indent=2), "utf-8")


def find_rust(cache: Cache, key: RustKey) -> Path | None:
    """Find the libraries of a key in the cache.

    Parameters
    ----------
    cache : Cache
        The cache.
    key : RustKey
        The key.

    Returns
    -------
    Path or None
        The folder, checked, or None.
    """
    return cache.lookup(key.folder_name(), lambda found: verify(found, key))


def key_of_rust(tools: RustTools, march: str, abi: str) -> RustKey:
    """Build the key of a request for Rust.

    Parameters
    ----------
    tools : RustTools
        The compiler.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.

    Returns
    -------
    RustKey
        The key.
    """
    target = target_for(library_march(march), abi, tools.features())
    return RustKey(tools.identity(), target)


def resolve_rust(
    tools: RustTools, request: tuple[str, str], cache: Cache
) -> RustLibraries:
    """Find the `core` and `alloc` of a core, building them when needed.

    The image carries no library of a target, so they are always the
    ones of the cache.

    Parameters
    ----------
    tools : RustTools
        The compiler and the `cargo`.
    request : tuple of (str, str)
        The `-march` and `-mabi` values.
    cache : Cache
        The cache.

    Returns
    -------
    RustLibraries
        The key and the folder.
    """
    key = key_of_rust(tools, request[0], request[1])
    folder = ensure(
        cache,
        key.folder_name(),
        lambda found: verify(found, key),
        lambda out: build(tools, key, out),
    )
    return RustLibraries(key, folder)
