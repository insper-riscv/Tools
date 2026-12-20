"""Deriva os pares `-march` e `-mabi` de plataformas e perfis."""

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
    """Um par de `-march` e `-mabi` e de onde ele vem.

    Parameters
    ----------
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    source : str
        O arquivo de plataforma, o perfil ou a linha de comando.
    """

    march: str
    abi: str
    source: str


def of_core(core: dict[str, Any], source: str) -> Request:
    """Deriva o pedido de um bloco `core`, como o Tools o compila.

    Parameters
    ----------
    core : dict of {str: Any}
        `xlen`, `base` e `extensions`.
    source : str
        De onde o bloco vem.

    Returns
    -------
    Request
        O par.
    """
    return Request(march_of(core), abi_of(core), source)


def of_profile(name: str, source: str | None = None) -> Request:
    """Deriva o pedido de um nome de perfil.

    Parameters
    ----------
    name : str
        Um perfil como `rv32im_zicsr`.
    source : str, optional
        De onde o nome vem. Por padrão, o próprio nome.

    Returns
    -------
    Request
        O par.
    """
    return of_core(legacy_to_core(name, []), source or f"profile {name}")


def _yaml_mapping(path: Path) -> dict[str, Any]:
    """Lê um arquivo YAML, sem dar nada quando não é um mapeamento.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    dict of {str: Any}
        O mapeamento, vazio quando o arquivo não é um YAML válido ou
        não é um mapeamento.
    """
    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError, UnicodeDecodeError:
        return {}
    return cast("dict[str, Any]", data) if isinstance(data, dict) else {}


def _is_core(block: object) -> bool:
    """Diz se um valor é o bloco `core` de uma plataforma.

    Parameters
    ----------
    block : object
        O valor de `core`.

    Returns
    -------
    bool
        True para um mapeamento com `xlen` (ou o `type`, recusado),
        `base` e `extensions`.
    """
    if not isinstance(block, dict):
        return False
    keys = set(cast("dict[str, Any]", block))
    return keys >= _CORE_KEYS and bool(keys & _WIDTH_KEYS)


def _with_hints(core: dict[str, Any]) -> dict[str, Any]:
    """Junta os `hints` de um bloco `core` às extensões dele.

    Parameters
    ----------
    core : dict of {str: Any}
        O bloco.

    Returns
    -------
    dict of {str: Any}
        O bloco sem `hints`.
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
    """Lê, validado, o bloco `core` de um arquivo de plataforma.

    Um alvo do `new-project` lista os hints à parte, em `hints`, e aqui
    eles se juntam às extensões como fazem na plataforma que ele
    escreve.

    Parameters
    ----------
    path : Path
        O YAML da plataforma.
    source : str, optional
        O nome a relatar. Por padrão, o caminho.

    Returns
    -------
    dict of {str: Any}
        `xlen`, `base` e `extensions`.

    Raises
    ------
    ValueError
        O arquivo não tem um bloco `core` válido.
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
    """Deriva o pedido de um arquivo de plataforma.

    Parameters
    ----------
    path : Path
        O YAML da plataforma.
    source : str
        O nome a relatar.

    Returns
    -------
    Request
        O par do bloco `core` dele.
    """
    return of_core(core_block(path, source), source)


def _is_spec(data: dict[str, Any]) -> bool:
    """Diz se um mapeamento é uma especificação de perfis.

    Parameters
    ----------
    data : dict of {str: Any}
        O arquivo.

    Returns
    -------
    bool
        True quando ele tem uma base e uma lista de extensões com nomes.
    """
    listed = data.get("extensions")
    if not isinstance(listed, list) or not ({"base", "bases"} & set(data)):
        return False
    return all(
        isinstance(item, dict) and "name" in item
        for item in cast("list[object]", listed)
    )


def of_spec(path: Path, source: str) -> list[Request]:
    """Deriva o pedido de cada perfil de uma especificação.

    Parameters
    ----------
    path : Path
        O YAML da especificação, como `profiles/matrix.yaml`.
    source : str
        O nome a relatar.

    Returns
    -------
    list of Request
        Um por perfil de uma amostra da matriz, que tem cada extensão
        sozinha, mais os perfis que escolhem cada biblioteca (a base,
        `M`, `Zmmul` e `B`). A matriz é grande demais para listar.
    """
    spec = profiles.load_spec(path)
    chosen = [
        *profiles.combinations(spec, LIBRARY_CHOICES),
        *profiles.sample(spec, _SAMPLE),
    ]
    names = dict.fromkeys(profile.name for profile in chosen)
    return [of_profile(name, f"{source}:{name}") for name in names]


def _yaml_files(root: Path) -> Iterator[Path]:
    """Percorre os arquivos YAML de uma árvore.

    Parameters
    ----------
    root : Path
        A pasta.

    Yields
    ------
    Path
        Cada `.yaml` ou `.yml` fora das pastas puladas, em ordem.
    """
    for folder, folders, files in root.walk():
        folders[:] = sorted(set(folders) - _SKIPPED)
        for name in sorted(files):
            if name.endswith((".yaml", ".yml")):
                yield folder / name


def _of_file(path: Path, source: str) -> list[Request]:
    """Lista os pedidos que um arquivo YAML representa.

    Parameters
    ----------
    path : Path
        O arquivo.
    source : str
        O nome a relatar.

    Returns
    -------
    list of Request
        Um para uma plataforma, um por perfil para uma especificação e
        nenhum para qualquer outro arquivo.
    """
    data = _yaml_mapping(path)
    if _is_core(data.get("core")):
        return [of_platform(path, source)]
    return of_spec(path, source) if _is_spec(data) else []


def discover(roots: list[Path]) -> tuple[list[Request], list[str]]:
    """Acha em pastas as plataformas e especificações de perfis.

    Parameters
    ----------
    roots : list of Path
        As pastas.

    Returns
    -------
    tuple of (list of Request, list of str)
        Os pedidos e a mensagem de cada arquivo que não pôde ser lido
        como plataforma ou especificação.

    Raises
    ------
    ValueError
        Uma pasta não existe ou nada é achado.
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
