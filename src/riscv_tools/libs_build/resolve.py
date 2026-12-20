"""Resolve as bibliotecas com que um `-march` e um `-mabi` ligam."""

from dataclasses import dataclass, replace
from pathlib import Path
from typing import NamedTuple

from riscv_tools.libs_build.cache import Cache
from riscv_tools.libs_build.choice import Prober, is_prebuilt
from riscv_tools.libs_build.debug import library_sources, write_gdbinit
from riscv_tools.libs_build.generate import (
    Builder,
    builder_digest,
    ensure,
)
from riscv_tools.libs_build.image import image_commits, root_libgcc_only
from riscv_tools.libs_build.key import (
    CacheKey,
    library_march,
)
from riscv_tools.libs_build.stamp import verify
from riscv_tools.libs_build.threads import POSIX, headers_digest

# A pasta do cache de um projeto, sob a raiz dele.
DEFAULT_CACHE = Path("build") / "libs"


class Request(NamedTuple):
    """O que um programa pede às bibliotecas.

    Parameters
    ----------
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    pthread : Path, optional
        A pasta do `pthread.h` de um programa com threads. É None no
        modelo sem elas.
    generator : str, optional
        O programa gerador, cujo resumo entra na chave. Vazio para uma
        chave sem ele.
    """

    march: str
    abi: str
    pthread: Path | None = None
    generator: str = ""


@dataclass(frozen=True)
class Libraries:
    """Onde estão as bibliotecas de um pedido.

    Parameters
    ----------
    key : CacheKey
        A chave do pedido.
    folder : Path or None
        A pasta do cache com as bibliotecas geradas. É None quando a
        imagem tem a variante ou, numa simulação (dry run), quando
        nenhuma foi gerada ainda.
    prebuilt : bool
        True quando a imagem já tem a variante, de modo que não há o que
        pôr na linha de link.
    """

    key: CacheKey
    folder: Path | None
    prebuilt: bool = False


def key_of(
    march: str,
    abi: str,
    prefix: Path,
    pthread: Path | None = None,
    generator: str = "",
) -> CacheKey:
    """Monta a chave de um pedido sobre a toolchain de uma imagem.

    Parameters
    ----------
    march : str
        O valor de `-march` do pedido.
    abi : str
        O valor de `-mabi`.
    prefix : Path
        A pasta da toolchain com os arquivos de tag da imagem.
    pthread : Path, optional
        A pasta do `pthread.h` do modelo com threads.
    generator : str, optional
        O programa gerador, cujo resumo entra na chave.

    Returns
    -------
    CacheKey
        A chave. O `-march` dela não tem `Zicsr` e similares.
    """
    picolibc, gcc = image_commits(prefix)
    short = library_march(march)
    key = CacheKey(short, abi, picolibc, gcc)
    key = replace(key, libgcc=root_libgcc_only(prefix))
    if generator:
        key = replace(key, builder=builder_digest(generator))
    if pthread is None:
        return key
    return replace(key, pthread=headers_digest(pthread))


def resolve(
    toolchain: Prober,
    prefix: Path,
    request: Request,
    cache: Cache,
    builder: Builder,
) -> Libraries:
    """Acha as bibliotecas de um pedido, gerando-as quando preciso.

    Parameters
    ----------
    toolchain : Prober
        A toolchain da imagem.
    prefix : Path
        A pasta da toolchain com os arquivos de tag da imagem.
    request : Request
        O `-march`, o `-mabi`, os cabeçalhos das threads e o gerador.
    cache : Cache
        O cache de bibliotecas geradas, que também recebe o `gdbinit`
        que acha os fontes delas.
    builder : Builder
        O que gera uma variante que a imagem não tem.

    Returns
    -------
    Libraries
        A chave e a pasta, ou nenhuma pasta quando a imagem já a tem.
    """
    key = key_of(
        request.march,
        request.abi,
        prefix,
        request.pthread,
        request.generator,
    )
    # A imagem não traz bibliotecas com threads.
    if request.pthread is None and is_prebuilt(toolchain, key.march, key.mabi):
        return Libraries(key, None, prebuilt=True)
    folder = ensure(
        cache,
        key.folder_name(),
        lambda found: verify(found, key),
        lambda out: builder(key, out),
    )
    write_gdbinit(cache.root, library_sources(prefix, folder))
    return Libraries(key, folder)


def find(cache: Cache, key: CacheKey) -> Path | None:
    """Acha no cache as bibliotecas de uma chave.

    Parameters
    ----------
    cache : Cache
        O cache.
    key : CacheKey
        A chave.

    Returns
    -------
    Path or None
        A pasta, já conferida, ou None.
    """
    return cache.lookup(key.folder_name(), lambda found: verify(found, key))


def link_flags(libraries: Libraries) -> list[str]:
    """Escreve as opções que fazem um link usar as bibliotecas geradas.

    O `-B` acha o `crt0` gerado e o `-L` vem antes das pastas da imagem,
    porque o linker pega a primeira `libc.a` que encontra. O
    `picolibc.specs` da imagem continua valendo, já que o build sem
    multilib não gera um.

    Parameters
    ----------
    libraries : Libraries
        O resultado de `resolve`.

    Returns
    -------
    list of str
        `-B<pasta>/` e `-L<pasta>`, ou nada quando a imagem tem a
        variante.
    """
    if libraries.folder is None:
        return []
    return [f"-B{libraries.folder}/", f"-L{libraries.folder}"]


def header_flags(libraries: Libraries) -> list[str]:
    """Escreve as opções para uma compilação C++ usar os cabeçalhos.

    Com threads, as referências da `libstdc++` a `pthread` não podem ser
    fracas, pois um link estático as deixaria sem definição.

    Parameters
    ----------
    libraries : Libraries
        O resultado de `resolve`.

    Returns
    -------
    list of str
        `-isystem<pasta>/include` e, com threads POSIX,
        `-D_GLIBCXX_GTHREAD_USE_WEAK=0`; nada quando a imagem tem a
        variante.
    """
    if libraries.folder is None:
        return []
    flags = [f"-isystem{libraries.folder / 'include'}"]
    if libraries.key.threads == POSIX:
        flags.append("-D_GLIBCXX_GTHREAD_USE_WEAK=0")
    return flags
