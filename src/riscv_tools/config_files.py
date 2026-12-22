"""Leitura de arquivos de configuração com a cadeia `extends:`.

Módulo leve, sem dependência dos módulos de domínio, para que o
catálogo de placas leia seus arquivos sem puxar a configuração de todos
os módulos (ver `riscv_tools.settings`).
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools import check_names
from riscv_tools.config_schema import key_lines, validate_config
from riscv_tools.mapping_access import subdict
from riscv_tools.memory_map.config_view import (
    config_from_platform,
    paths_from_platform,
)
from riscv_tools.run_overrides import NO_OVERRIDES, RunOverrides

LOG = logging.getLogger(__name__)


def deep_merge(
    base: dict[str, Any], overlay: dict[str, Any]
) -> dict[str, Any]:
    """Mescla overlay sobre base, recursivamente (overlay vence).

    Devolve um dict novo, sem alterar nenhum dos argumentos.

    Parameters
    ----------
    base : dict of {str: Any}
        O dict de partida. As chaves e os valores dele valem onde
        overlay não os sobrescreve.
    overlay : dict of {str: Any}
        O dict posto por cima. Para cada chave, se base e overlay têm
        um dict ali, eles são mesclados recursivamente; senão o valor de
        overlay vence por inteiro (inclusive trocando um dict de base
        por algo que não é dict, ou o contrário).

    Returns
    -------
    dict of {str: Any}
        Um dict novo que combina base e overlay. Nenhuma das entradas é
        alterada.
    """
    result = dict(base)

    for key, value in overlay.items():
        existing = result.get(key)
        if isinstance(value, dict) and isinstance(existing, dict):
            result[key] = deep_merge(
                cast(dict[str, Any], existing), cast(dict[str, Any], value)
            )
        else:
            result[key] = value

    return result


def read_config(path: Path) -> dict[str, Any]:
    """Lê um arquivo de configuração com a cadeia `extends:` resolvida.

    Diferente de `load_config`, não põe padrão de módulo nenhum, por
    isso o resultado é exatamente o que os arquivos dizem.

    Parameters
    ----------
    path : Path
        O arquivo de configuração a ler.

    Returns
    -------
    dict of {str: Any}
        O conteúdo do arquivo mesclado sobre as bases dele.
    """
    return read_project_config(Path(path), ())


def read_with_bases(
    path: Path, base_of: Callable[[Path, str], Path]
) -> dict[str, Any]:
    """Lê um arquivo com `extends:`, nomeando a base por uma regra.

    A mesma mesclagem de `read_config`, para um catálogo cujos arquivos
    nomeiam a base por algo que não é um caminho relativo (o catálogo de
    chips nomeia o chip, e `base_of` transforma o nome no arquivo).

    Parameters
    ----------
    path : Path
        O arquivo a ler.
    base_of : Callable of (Path, str) to Path
        Recebe o arquivo que tem a chave `extends` e o valor dela, e
        devolve o arquivo da base.

    Returns
    -------
    dict of {str: Any}
        O conteúdo do arquivo mesclado sobre as bases, sem `extends`.

    Raises
    ------
    ValueError
        A cadeia `extends` volta a um arquivo que já está nela.
    """
    return read_project_config(Path(path), (), base_of)


def _relative_base(path: Path, ref: str) -> Path:
    """Nomeia a base como um caminho relativo ao arquivo.

    Parameters
    ----------
    path : Path
        O arquivo que tem a chave `extends`.
    ref : str
        O valor da chave.

    Returns
    -------
    Path
        O arquivo da base.
    """
    return path.parent / ref


def load_yaml(path: Path) -> object:
    """Lê um arquivo YAML.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    object
        O que o arquivo contém; None para um arquivo vazio.

    Raises
    ------
    ValueError
        O arquivo não é um YAML válido.
    """
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"{path}: invalid YAML: {error}") from error


def read_project_config(
    path: Path,
    chain: tuple[Path, ...],
    base_of: Callable[[Path, str], Path] = _relative_base,
    overrides: RunOverrides = NO_OVERRIDES,
) -> dict[str, Any]:
    """Lê um arquivo de configuração e resolve o `extends:` dele.

    `extends: <path>` (relativo ao arquivo que o nomeia) faz desse
    arquivo a base sobre a qual este é mesclado, com as mesmas regras
    de `deep_merge`, de modo que uma variante só precisa dizer o que
    muda. `memory_map: <path>` nomeia o mapa da plataforma, cujos
    endereços, tamanhos e larguras de endereço de memória substituem os
    que o arquivo daria.

    Parameters
    ----------
    path : Path
        O arquivo de configuração a ler.
    chain : tuple of Path
        Os arquivos já sendo resolvidos, para recusar um ciclo.
    base_of : Callable of (Path, str) to Path, optional
        Transforma o valor de `extends` no arquivo da base; por padrão,
        um caminho relativo ao arquivo que o nomeia.
    overrides : RunOverrides, optional
        As opções globais da linha de comando, passadas ao mapa da
        plataforma.

    Returns
    -------
    dict of {str: Any}
        O conteúdo do arquivo mesclado sobre a base, sem a chave
        `extends`.

    Raises
    ------
    ValueError
        A cadeia `extends` volta a um arquivo que já está nela, ou uma
        chave de seção tipada tem nome ou tipo que o esquema recusa
        (veja `riscv_tools.config_schema`).
    """
    resolved = path.resolve()
    if resolved in chain:
        loop = " -> ".join(str(p) for p in (*chain, resolved))
        raise ValueError(f"config `extends` loop: {loop}")

    check_names.refuse(path)
    LOG.debug("config %s", path)
    loaded = load_yaml(path)
    if loaded is None:
        loaded = cast("dict[str, Any]", {})
    if not isinstance(loaded, dict):
        raise ValueError(f"{path}: not a YAML mapping")
    data = cast("dict[str, Any]", loaded)
    validate_config(data, path, key_lines(path.read_text(encoding="utf-8")))
    base_ref = data.pop("extends", None)
    map_ref = data.pop("memory_map", None)
    base: dict[str, Any] = {}
    if base_ref is not None:
        base = read_project_config(
            base_of(path, str(base_ref)),
            (*chain, resolved),
            base_of,
            overrides,
        )
    if map_ref is not None:
        platform_file = path.parent / str(map_ref)
        # O banco da imagem pode vir da base. Os caminhos do `generate`
        # do mapa valem como padrão, e o que o arquivo diz vence.
        own = subdict(data, "flash_image")
        inherited = subdict(base, "flash_image")
        bank = {**inherited, **own}.get("bank")
        data = deep_merge(
            paths_from_platform(platform_file, bank, overrides), data
        )
        # o mapa da plataforma é a única fonte dos endereços e tamanhos,
        # por isso vence o que este arquivo ou as bases dizem
        data = deep_merge(data, config_from_platform(platform_file, overrides))
    return deep_merge(base, data)
