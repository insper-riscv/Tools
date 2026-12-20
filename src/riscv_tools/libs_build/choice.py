"""Decide se a imagem já leva a biblioteca de um pedido."""

from pathlib import Path
from typing import Protocol

from riscv_tools.libs_build.key import NEUTRAL_EXTENSIONS
from riscv_tools.multilib.arch import Arch
from riscv_tools.multilib.objects import ObjectInfo
from riscv_tools.multilib.toolchain import in_folder

# As bibliotecas que o link de um programa C++ precisa da variante. A
# libgcc entra porque há imagem que só traz a da variante padrão.
_NEEDED = ("libgcc.a", "libc.a", "libstdc++.a")
ROOT = "."


class Prober(Protocol):
    """O que a decisão pede a um `multilib.Toolchain`."""

    def probe(
        self, march: str | None = None, abi: str | None = None
    ) -> ObjectInfo:
        """Compila um objeto vazio e lê o que o GCC registra."""
        ...

    def variants(self, march: str, abi: str) -> list[tuple[Arch, str]]:
        """Lista as variantes com que a toolchain foi construída."""
        ...

    def multidir(self, march: str, abi: str) -> str:
        """Lê a pasta de bibliotecas do GCC para uma variante."""
        ...

    def library(self, march: str, abi: str, name: str) -> Path | None:
        """Acha o arquivo que o driver liga para uma biblioteca."""
        ...


def _is_listed(toolchain: Prober, march: str, abi: str) -> bool:
    """Diz se uma variante do GCC tem exatamente este pedido.

    Parameters
    ----------
    toolchain : Prober
        A toolchain da imagem.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.

    Returns
    -------
    bool
        True quando uma variante, ou a padrão, tem a mesma largura, a
        mesma ABI e as mesmas extensões em que o compilador expande o
        pedido.

    Raises
    ------
    ValueError
        O compilador não registra arquitetura nos objetos.
    """
    wanted = toolchain.probe(march, abi)
    default = toolchain.probe()
    if wanted.arch is None or default.arch is None:
        raise ValueError("the compiler records no architecture in objects")
    built = [
        (arch.xlen, arch.names - NEUTRAL_EXTENSIONS, built_abi)
        for arch, built_abi in toolchain.variants(march, abi)
    ]
    default_names = default.arch.names - NEUTRAL_EXTENSIONS
    built.append((default.xlen, default_names, default.abi))
    names = wanted.arch.names - NEUTRAL_EXTENSIONS
    return (wanted.xlen, names, abi) in built


def _has_files(toolchain: Prober, march: str, abi: str) -> bool:
    """Diz se as bibliotecas da variante estão no disco.

    O GCC lista todas as variantes com que foi construído, mas a imagem
    pode levar as bibliotecas de só algumas. Numa variante sem elas o
    driver recorre à biblioteca de outra pasta, então o arquivo tem de
    estar na pasta da variante.

    Parameters
    ----------
    toolchain : Prober
        A toolchain da imagem.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.

    Returns
    -------
    bool
        True quando `libgcc.a`, `libc.a` e `libstdc++.a` da variante
        existem.
    """
    folder = toolchain.multidir(march, abi)
    for name in _NEEDED:
        found = toolchain.library(march, abi, name)
        if found is None:
            return False
        if not in_folder(found, folder):
            return False
    return True


def is_prebuilt(toolchain: Prober, march: str, abi: str) -> bool:
    """Diz se a imagem tem a biblioteca exatamente deste pedido.

    O GCC escolhe, entre as variantes com que foi construído, a mais
    próxima do pedido, e uma exata sempre vence. Assim, a biblioteca
    existe quando alguma variante (ou a padrão) tem a mesma largura, a
    mesma ABI e as mesmas extensões em que o compilador expande o
    pedido, e os arquivos dela estão na imagem.

    Parameters
    ----------
    toolchain : Prober
        A toolchain da imagem.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.

    Returns
    -------
    bool
        True quando nenhuma biblioteca precisa ser gerada.
    """
    return _is_listed(toolchain, march, abi) and _has_files(
        toolchain, march, abi
    )
