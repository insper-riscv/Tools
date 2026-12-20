"""Lê e confere o `stamp.json` que o `libs-build` escreve."""

import hashlib
import json
from pathlib import Path
from typing import Any, cast

from riscv_tools.libs_build.key import CacheKey, LibsBuildError

STAMP = "stamp.json"
# Sem esses arquivos o link com a libc e a libstdc++ próprias falha.
REQUIRED = (
    "libc.a",
    "libstdc++.a",
    "libsupc++.a",
    "picolibc.ld",
    "include/bits/c++config.h",
)
# Onde a imagem só tem os da variante padrão, o GCC os pegaria de lá.
_REQUIRED_LIBGCC = ("libgcc.a", "crtbegin.o", "crtend.o")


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
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read(folder: Path) -> dict[str, Any]:
    """Lê o carimbo de uma pasta.

    Parameters
    ----------
    folder : Path
        A pasta.

    Returns
    -------
    dict of {str: Any}
        O mapeamento do JSON.

    Raises
    ------
    LibsBuildError
        O carimbo falta ou não é um mapeamento JSON.
    """
    path = folder / STAMP
    try:
        data: object = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LibsBuildError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise LibsBuildError(f"{path} is not a JSON mapping")
    return cast("dict[str, Any]", data)


def _mismatch(stamp: dict[str, Any], key: CacheKey) -> list[str]:
    """Lista os campos de um carimbo que diferem da chave.

    Parameters
    ----------
    stamp : dict of {str: Any}
        O carimbo lido.
    key : CacheKey
        A chave esperada.

    Returns
    -------
    list of str
        Um texto `field: found, expected` por diferença.
    """
    expected: dict[str, Any] = {
        "march": key.march,
        "mabi": key.mabi,
        "width": key.width,
        "picolibc_commit": key.picolibc_commit,
        "gcc_commit": key.gcc_commit,
    }
    # Um carimbo sem `threads` é de um libs-build sem o modelo posix.
    found = {"threads": "single", **stamp}
    expected["threads"] = key.threads
    return [
        f"{name}: {found.get(name)!r}, expected {value!r}"
        for name, value in expected.items()
        if found.get(name) != value
    ]


def _hash_errors(stamp: dict[str, Any], folder: Path) -> list[str]:
    """Lista as bibliotecas cujo hash não é o do carimbo.

    Parameters
    ----------
    stamp : dict of {str: Any}
        O carimbo lido.
    folder : Path
        A pasta das bibliotecas.

    Returns
    -------
    list of str
        Um texto por arquivo que falta ou difere.
    """
    hashes = stamp.get("sha256")
    if not isinstance(hashes, dict):
        return ["sha256: the stamp has no hash of the libraries"]
    errors: list[str] = []
    for name, recorded in cast("dict[str, object]", hashes).items():
        path = folder / name
        if not path.is_file():
            errors.append(f"{name}: listed in the stamp and missing")
        elif _sha256(path) != recorded:
            errors.append(f"{name}: the hash differs from the stamp")
    return errors


def verify(folder: Path, key: CacheKey) -> list[str]:
    """Confere uma pasta de bibliotecas contra a chave esperada.

    Parameters
    ----------
    folder : Path
        A pasta.
    key : CacheKey
        A chave esperada.

    Returns
    -------
    list of str
        Os problemas achados. Vazia quando a pasta é a da chave.
    """
    try:
        stamp = _read(folder)
    except LibsBuildError as error:
        return [str(error)]
    problems = _mismatch(stamp, key)
    required = (*REQUIRED, *(_REQUIRED_LIBGCC if key.libgcc else ()))
    problems += [
        f"{name}: missing"
        for name in required
        if not (folder / name).is_file()
    ]
    # Uma biblioteca sem resumo no carimbo não tem o conteúdo conferido.
    hashes = stamp.get("sha256")
    if isinstance(hashes, dict):
        recorded = cast("dict[str, object]", hashes)
        problems += [
            f"{name}: the stamp has no hash of it"
            for name in required
            if name.endswith(".a")
            and name not in recorded
            and (folder / name).is_file()
        ]
    if not any(folder.glob("crt0*.o")):
        problems.append("crt0*.o: missing")
    return problems + _hash_errors(stamp, folder)
