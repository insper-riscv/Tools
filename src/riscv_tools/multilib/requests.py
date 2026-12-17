"""Derive the `-march` and `-mabi` pairs of platforms and profiles."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools import profiles
from riscv_tools.memory_map.core_profile import infer, legacy_to_core
from riscv_tools.memory_map.march import (
    LIBRARY_CHOICES,
    abi_of,
    march_of,
)

# Perfis da amostra de uma matriz que o `-march` confere.
_SAMPLE = 200
# Pastas que não guardam plataformas do projeto.
_SKIPPED = frozenset({".git", ".venv", "venv", "node_modules", "build"})
_CORE_KEYS = frozenset({"base", "extensions"})
# `type` entra para o nome antigo ser recusado, e não ignorado.
_WIDTH_KEYS = frozenset({"xlen", "type"})


@dataclass(frozen=True)
class Request:
    """A `-march` and `-mabi` pair and where it comes from.

    Parameters
    ----------
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.
    source : str
        The platform file, the profile or the command line.
    """

    march: str
    abi: str
    source: str


def of_core(core: dict[str, Any], source: str) -> Request:
    """Derive the request of a `core` block, as the Tools compiles it.

    Parameters
    ----------
    core : dict of {str: Any}
        `xlen`, `base` and `extensions`.
    source : str
        Where the block comes from.

    Returns
    -------
    Request
        The pair.
    """
    return Request(march_of(core), abi_of(core), source)


def of_profile(name: str, source: str | None = None) -> Request:
    """Derive the request of a profile name.

    Parameters
    ----------
    name : str
        A profile such as `rv32im_zicsr`.
    source : str, optional
        Where the name comes from; by default the name itself.

    Returns
    -------
    Request
        The pair.
    """
    return of_core(legacy_to_core(name, []), source or f"profile {name}")


def _yaml_mapping(path: Path) -> dict[str, Any]:
    """Read a YAML file, giving nothing when it is not a mapping.

    Parameters
    ----------
    path : Path
        The file.

    Returns
    -------
    dict of {str: Any}
        The mapping, empty when the file is not valid YAML or not one.
    """
    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError, UnicodeDecodeError:
        return {}
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def _is_core(block: object) -> bool:
    """Tell whether a value is the `core` block of a platform.

    Parameters
    ----------
    block : object
        The value of `core`.

    Returns
    -------
    bool
        True for a mapping with `xlen` (or the refused `type`), `base`
        and `extensions`.
    """
    if not isinstance(block, dict):
        return False
    keys = set(cast("dict[str, Any]", block))
    return keys >= _CORE_KEYS and bool(keys & _WIDTH_KEYS)


def _with_hints(core: dict[str, Any]) -> dict[str, Any]:
    """Join the `hints` of a `core` block to its extensions.

    Parameters
    ----------
    core : dict of {str: Any}
        The block.

    Returns
    -------
    dict of {str: Any}
        The block without `hints`.
    """
    if "hints" not in core:
        return core
    listed = [
        *cast("list[str]", core["extensions"] or []),
        *cast("list[str]", core["hints"] or []),
    ]
    found = {key: value for key, value in core.items() if key != "hints"}
    found["extensions"] = list(dict.fromkeys(listed))
    return found


def core_block(path: Path, source: str | None = None) -> dict[str, Any]:
    """Read the `core` block of a platform file, validated.

    A target of `new-project` lists the hints apart, in `hints`, and
    they join the extensions here as they do in the platform it writes.

    Parameters
    ----------
    path : Path
        The platform YAML.
    source : str, optional
        The name to report; by default the path.

    Returns
    -------
    dict of {str: Any}
        `xlen`, `base` and `extensions`.

    Raises
    ------
    ValueError
        The file has no valid `core` block.
    """
    source = source or str(path)
    core = _yaml_mapping(path).get("core")
    if not _is_core(core):
        raise ValueError(f"{source}: no `core` block with xlen and base")
    block = _with_hints(cast("dict[str, Any]", core))
    try:
        infer(block, None, check_profile=False)
    except ValueError as error:
        raise ValueError(f"{source}: {error}") from error
    return block


def of_platform(path: Path, source: str) -> Request:
    """Derive the request of a platform file.

    Parameters
    ----------
    path : Path
        The platform YAML.
    source : str
        The name to report.

    Returns
    -------
    Request
        The pair of its `core` block.
    """
    return of_core(core_block(path, source), source)


def _is_spec(data: dict[str, Any]) -> bool:
    """Tell whether a mapping is a specification of profiles.

    Parameters
    ----------
    data : dict of {str: Any}
        The file.

    Returns
    -------
    bool
        True when it has a base and a list of extensions with names.
    """
    listed = data.get("extensions")
    if not isinstance(listed, list) or not ({"base", "bases"} & set(data)):
        return False
    return all(
        isinstance(item, dict) and "name" in item
        for item in cast("list[object]", listed)
    )


def of_spec(path: Path, source: str) -> list[Request]:
    """Derive the request of every profile of a specification.

    Parameters
    ----------
    path : Path
        The YAML of the specification, such as `profiles/matrix.yaml`.
    source : str
        The name to report.

    Returns
    -------
    list of Request
        One per profile of a sample of the matrix, which has each
        extension alone, plus the profiles that pick each library (the
        base, `M`, `Zmmul` and `B`). The matrix is too large to list.
    """
    spec = profiles.load_spec(path)
    chosen = [
        *profiles.combinations(spec, LIBRARY_CHOICES),
        *profiles.sample(spec, _SAMPLE),
    ]
    names = dict.fromkeys(profile.name for profile in chosen)
    return [of_profile(name, f"{source}:{name}") for name in names]


def _yaml_files(root: Path) -> Iterator[Path]:
    """Walk the YAML files of a tree.

    Parameters
    ----------
    root : Path
        The folder.

    Yields
    ------
    Path
        Each `.yaml` or `.yml` outside the skipped folders, sorted.
    """
    for folder, folders, files in root.walk():
        folders[:] = sorted(set(folders) - _SKIPPED)
        for name in sorted(files):
            if name.endswith((".yaml", ".yml")):
                yield folder / name


def _of_file(path: Path, source: str) -> list[Request]:
    """List the requests that one YAML file stands for.

    Parameters
    ----------
    path : Path
        The file.
    source : str
        The name to report.

    Returns
    -------
    list of Request
        One for a platform, one per profile for a specification and
        none for any other file.
    """
    data = _yaml_mapping(path)
    if _is_core(data.get("core")):
        return [of_platform(path, source)]
    return of_spec(path, source) if _is_spec(data) else []


def discover(roots: list[Path]) -> tuple[list[Request], list[str]]:
    """Find every platform and profile specification under some folders.

    Parameters
    ----------
    roots : list of Path
        The folders.

    Returns
    -------
    tuple of (list of Request, list of str)
        The requests and the message of each file that could not be
        read as a platform or specification.

    Raises
    ------
    ValueError
        A folder does not exist or nothing is found.
    """
    found: list[Request] = []
    broken: list[str] = []
    for root in roots:
        if not root.is_dir():
            raise ValueError(f"{root}: not a directory")
        for path in _yaml_files(root):
            source = f"{root.resolve().name}/{path.relative_to(root)}"
            try:
                found += _of_file(path, source)
            except ValueError as error:
                broken.append(str(error))
    if not found and not broken:
        raise ValueError("no platform or profile specification was found")
    return found, broken
