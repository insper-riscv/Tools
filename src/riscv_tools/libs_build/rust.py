"""Constrói `core` e `alloc` com `cargo -Zbuild-std`, por núcleo."""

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
    """O `rustc` e o `cargo` que constroem as bibliotecas.

    Parameters
    ----------
    rustc : str
        O compilador.
    cargo : str
        O gerenciador de pacotes.
    """

    rustc: str = "rustc"
    cargo: str = "cargo"

    def ask(self, args: list[str]) -> str:
        """Roda o `rustc` e dá o que ele imprime.

        Parameters
        ----------
        args : list of str
            Os argumentos.

        Returns
        -------
        str
            A saída padrão.

        Raises
        ------
        LibsBuildError
            O `rustc` falha.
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
        """Nomeia a versão do `rustc`.

        Returns
        -------
        str
            A release e o commit, como `1.100.1-20ddd0171...`.
        """
        fields = dict(
            line.split(": ", 1)
            for line in self.ask(["-vV"]).splitlines()
            if ": " in line
        )
        return f"{fields.get('release')}-{fields.get('commit-hash')}"

    def features(self) -> frozenset[str]:
        """Lista as features de alvo que o `rustc` conhece para RISC-V.

        Returns
        -------
        frozenset of str
            Os nomes.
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
    """O que decide o conteúdo das bibliotecas do Rust.

    Parameters
    ----------
    rustc : str
        A release e o commit do compilador.
    target : RustTarget
        O alvo e as features.
    """

    rustc: str
    target: RustTarget

    def folder_name(self) -> str:
        """Nomeia a pasta da chave no cache.

        Returns
        -------
        str
            `rust-<alvo>-<resumo>`.
        """
        text = json.dumps(asdict(self), sort_keys=True)
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
        return f"rust-{self.target.name}-{digest}"


@dataclass(frozen=True)
class RustLibraries:
    """Onde estão o `core` e o `alloc` de um núcleo e como usá-los.

    Parameters
    ----------
    key : RustKey
        A chave.
    folder : Path or None
        A pasta do cache. É None numa simulação (dry run) que não achou
        nada.
    """

    key: RustKey
    folder: Path | None

    @property
    def sysroot(self) -> Path | None:
        """Dá o `--sysroot` das bibliotecas.

        Returns
        -------
        Path or None
            A pasta, ou None quando nada foi gerado.
        """
        return None if self.folder is None else self.folder / "sysroot"

    @property
    def target(self) -> str:
        """Dá o valor de `--target`.

        Returns
        -------
        str
            O triple, ou o caminho do arquivo de especificação.
        """
        if self.key.target.spec and self.folder is not None:
            return str(self.folder / f"{self.key.target.name}.json")
        return self.key.target.name

    def rustflags(self) -> list[str]:
        """Escreve o `RUSTFLAGS` de um programa do núcleo.

        Returns
        -------
        list of str
            `--sysroot` e as features de alvo. Vazia quando nada foi
            gerado.
        """
        if self.sysroot is None:
            return []
        features = self.key.target.features
        return [f"--sysroot={self.sysroot}"] + (
            [f"-Ctarget-feature={features}"] if features else []
        )

    def cargo_flags(self) -> list[str]:
        """Dá as opções do `cargo` que um alvo próprio exige.

        Returns
        -------
        list of str
            `-Zjson-target-spec` para um arquivo de especificação.
        """
        return ["-Zjson-target-spec"] if self.key.target.spec else []


def _sha256(path: Path) -> str:
    """Calcula o hash de um arquivo.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    str
        O SHA-256, em hexadecimal.
    """
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rlibs(folder: Path, name: str) -> Path:
    """Nomeia a pasta de bibliotecas de um alvo numa pasta gerada.

    Parameters
    ----------
    folder : Path
        A pasta gerada.
    name : str
        O nome do alvo.

    Returns
    -------
    Path
        `sysroot/lib/rustlib/<alvo>/lib`.
    """
    return folder / "sysroot" / "lib" / "rustlib" / name / "lib"


def verify(folder: Path, key: RustKey) -> list[str]:
    """Confere uma pasta de bibliotecas do Rust contra a chave esperada.

    Parameters
    ----------
    folder : Path
        A pasta.
    key : RustKey
        A chave esperada.

    Returns
    -------
    list of str
        Os problemas achados. Vazia quando a pasta é a da chave.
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
    """Monta o ambiente do `cargo` de um build do `core`.

    Parameters
    ----------
    target : RustTarget
        O alvo.

    Returns
    -------
    dict of str to str
        O do processo sem as variáveis que parecem segredos e sem
        `CARGO_ENCODED_RUSTFLAGS`, com `RUSTFLAGS` e `RUSTC_BOOTSTRAP`.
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
    """Constrói numa pasta o `core` e o `alloc` de uma chave.

    Parameters
    ----------
    tools : RustTools
        O compilador e o `cargo`.
    key : RustKey
        A chave.
    out : Path
        A pasta, que recebe `sysroot` e `rust.json`.

    Raises
    ------
    LibsBuildError
        O `cargo` falha ou não deixa nenhuma `libcore`.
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
    """Lista as bibliotecas que as mensagens do `cargo` informam.

    O lugar onde o `cargo` as põe muda entre releases, por isso elas são
    lidas do que ele diz, e não procuradas na pasta do alvo.

    Parameters
    ----------
    messages : str
        A saída de `--message-format=json`.

    Returns
    -------
    list of Path
        Os arquivos `.rlib`, menos o do crate vazio.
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
    """Copia as bibliotecas do `cargo` para o sysroot e grava o carimbo.

    Parameters
    ----------
    libraries : list of Path
        As bibliotecas que o `cargo` construiu.
    key : RustKey
        A chave.
    out : Path
        A pasta da chave.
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
    """Acha no cache as bibliotecas de uma chave.

    Parameters
    ----------
    cache : Cache
        O cache.
    key : RustKey
        A chave.

    Returns
    -------
    Path or None
        A pasta, já conferida, ou None.
    """
    return cache.lookup(key.folder_name(), lambda found: verify(found, key))


def key_of_rust(tools: RustTools, march: str, abi: str) -> RustKey:
    """Monta a chave de um pedido para o Rust.

    Parameters
    ----------
    tools : RustTools
        O compilador.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.

    Returns
    -------
    RustKey
        A chave.
    """
    target = target_for(library_march(march), abi, tools.features())
    return RustKey(tools.identity(), target)


def resolve_rust(
    tools: RustTools, request: tuple[str, str], cache: Cache
) -> RustLibraries:
    """Acha o `core` e o `alloc` de um núcleo, ou os constrói.

    A imagem não leva biblioteca de nenhum alvo, então elas são sempre
    as do cache.

    Parameters
    ----------
    tools : RustTools
        O compilador e o `cargo`.
    request : tuple of (str, str)
        Os valores de `-march` e `-mabi`.
    cache : Cache
        O cache.

    Returns
    -------
    RustLibraries
        A chave e a pasta.
    """
    key = key_of_rust(tools, request[0], request[1])
    folder = ensure(
        cache,
        key.folder_name(),
        lambda found: verify(found, key),
        lambda out: build(tools, key, out),
    )
    return RustLibraries(key, folder)
