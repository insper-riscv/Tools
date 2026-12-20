"""O que as bibliotecas acrescentam à compilação de um teste."""

import functools
from pathlib import Path
from typing import Any

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.generate import BUILDER, run_builder
from riscv_tools.libs_build.image import toolchain_prefix
from riscv_tools.libs_build.resolve import (
    Libraries,
    Request,
    header_flags,
    link_flags,
    resolve,
)
from riscv_tools.multilib.toolchain import Toolchain, readelf_of


@functools.cache
def _libraries(
    gcc: str, request: Request, cache: str, builder: str
) -> Libraries:
    """Resolve as bibliotecas de um pedido uma vez por processo.

    Parameters
    ----------
    gcc : str
        O driver.
    request : Request
        O `-march`, o `-mabi` e os cabeçalhos das threads.
    cache : str
        A pasta do cache.
    builder : str
        O gerador da imagem.

    Returns
    -------
    Libraries
        A chave e a pasta, se houver.
    """
    return resolve(
        Toolchain(gcc, readelf_of(gcc)),
        toolchain_prefix(gcc),
        request,
        Cache(Path(cache)),
        run_builder(builder, request.pthread),
    )


def library_flags(
    toolchain_cfg: dict[str, Any], march: str, abi: str, cxx: bool
) -> list[str]:
    """Dá as opções das bibliotecas geradas de que um teste precisa.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto. Nela,
        `libs_cache` é a pasta do cache (absoluta), `libs_build` nomeia
        o gerador e `pthread_include` é a pasta de um projeto C++ com
        threads.
    march : str
        O valor de `-march` do teste.
    abi : str
        O valor de `-mabi` do teste.
    cxx : bool
        True para um teste C++, que também precisa dos cabeçalhos.

    Returns
    -------
    list of str
        Nada sem `libs_cache` ou quando a imagem tem a variante. Caso
        contrário, `-B` e `-L` da pasta e, só em C++, `-isystem` dos
        cabeçalhos (com threads POSIX, também
        `-D_GLIBCXX_GTHREAD_USE_WEAK=0`).
    """
    cache = toolchain_cfg.get("libs_cache")
    if not cache:
        return []
    builder = str(toolchain_cfg.get("libs_build") or BUILDER)
    include = toolchain_cfg.get("pthread_include") if cxx else None
    pthread = Path(str(include)) if include else None
    found = _libraries(
        str(toolchain_cfg["gcc"]),
        Request(march, abi, pthread, builder),
        str(cache),
        builder,
    )
    return [*(header_flags(found) if cxx else []), *link_flags(found)]
