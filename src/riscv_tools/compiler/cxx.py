"""C++ sobre a picolibc: quais flags, qual driver, qual biblioteca.

`toolchain.cxx: true` (com `toolchain.libc: picolibc` ou um arquivo
`toolchain.specs`) permite escrever um teste em C++ (`src.cc` ou
`src.cpp`). O teste é compilado e ligado pelo driver `g++`, contra a
`libstdc++` que a toolchain traz para a ISA do teste.
"""

import functools
import os
from pathlib import Path
from typing import Any, cast

from riscv_tools.multilib.toolchain import in_folder
from riscv_tools.process import NO_LIMIT, allow_only, run_tool

#: Sufixos das fontes compiladas como C++.
CXX_SUFFIXES = (".cc", ".cpp")

#: Flags que só uma compilação C++ aceita: uma compilação C da mesma
#: linha para nelas, com todo diagnóstico como erro.
CXX_ONLY_FLAGS = (
    "-std=",
    "-frtti",
    "-fno-rtti",
    "-fthreadsafe-statics",
    "-fno-threadsafe-statics",
    "-fuse-cxa-atexit",
    "-fno-use-cxa-atexit",
    "-fno-sized-deallocation",
    "-fcoroutines",
)

#: Flags de todo fonte C++: o C++23 com as extensões do GCC (gnu++23) e
#: todo aviso como erro, o par de `build.C_STANDARD_FLAGS`.
CXX_STANDARD_FLAGS = ["-std=gnu++23", "-Wall", "-Wextra", "-Werror"]

#: O linker script da picolibc para C++ (o de C é `picolibc.ld`).
CXX_LINKER_SCRIPT = "picolibcpp.ld"

#: O arquivo specs da picolibc que liga os objetos de início e de fim
#: com que o runtime de C++ registra seus quadros de unwind.
CXX_SPECS = "picolibcpp.specs"

#: A biblioteca do runtime de C++ de que a ligação precisa.
LIBSTDCXX = "libstdc++.a"


class CxxLibraryMissingError(ValueError):
    """A toolchain não tem `libstdc++` para a variante de um teste."""


def without_cxx_only_flags(flags: list[str]) -> list[str]:
    """Descarta as flags que uma compilação C recusa.

    Parameters
    ----------
    flags : list of str
        As flags extras do gcc de um projeto.

    Returns
    -------
    list of str
        As flags sem as de `CXX_ONLY_FLAGS`, que ficam de fora da
        compilação das fontes C e assembly de um teste C++.
    """
    return [flag for flag in flags if not flag.startswith(CXX_ONLY_FLAGS)]


def is_cxx_source(path: Path) -> bool:
    """Informa se um arquivo fonte é compilado como C++.

    Parameters
    ----------
    path : Path
        O arquivo fonte.

    Returns
    -------
    bool
        True para `.cc` e `.cpp`.
    """
    return path.suffix in CXX_SUFFIXES


def cxx_enabled(toolchain_cfg: dict[str, Any]) -> bool:
    """Lê `toolchain.cxx` e confere se combina com o resto da seção.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.

    Returns
    -------
    bool
        O valor de `cxx` (False quando ausente).

    Raises
    ------
    ValueError
        `cxx` não é um booleano, ou é verdadeiro sem a picolibc (`libc:
        picolibc`, ou um arquivo `specs`, que a inclui).
    """
    cxx = toolchain_cfg.get("cxx", False)
    if not isinstance(cxx, bool):
        raise ValueError(f"toolchain.cxx must be true or false, got {cxx!r}")
    if cxx and not (
        toolchain_cfg.get("specs") or toolchain_cfg.get("libc") == "picolibc"
    ):
        raise ValueError(
            "toolchain.cxx needs toolchain.libc: picolibc "
            "(or a toolchain.specs file)"
        )
    return cxx


def cxx_options(toolchain_cfg: dict[str, Any]) -> list[str]:
    """Lê `toolchain.cxx_options`, as flags extras das fontes C++.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.

    Returns
    -------
    list of str
        As flags, como `-fno-exceptions` e `-fno-rtti` para um programa
        menor. Elas vão só para a compilação e a ligação das fontes C++
        (vazia quando ausente).

    Raises
    ------
    ValueError
        `cxx_options` não é uma lista de strings.
    """
    options = cast("object", toolchain_cfg.get("cxx_options") or [])
    if not isinstance(options, list) or not all(
        isinstance(option, str) for option in cast("list[object]", options)
    ):
        raise ValueError("toolchain.cxx_options must be a list of strings")
    return list(cast("list[str]", options))


def gxx_for(toolchain_cfg: dict[str, Any]) -> str:
    """Dá o nome do driver `g++` da toolchain.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; `gxx` o nomeia
        diretamente, senão é o `gcc` com o final `gcc` trocado por
        `g++`.

    Returns
    -------
    str
        O nome ou o caminho do binário.

    Raises
    ------
    ValueError
        Não há `gxx` e `gcc` não termina em `gcc`.
    """
    named = toolchain_cfg.get("gxx")
    if named:
        return str(named)
    gcc = str(toolchain_cfg["gcc"])
    if not gcc.endswith("gcc"):
        raise ValueError(
            f"cannot derive the g++ of {gcc!r}: set toolchain.gxx"
        )
    return gcc.removesuffix("gcc") + "g++"


def cxx_flags(
    toolchain_cfg: dict[str, Any], own_linker: bool = False
) -> list[str]:
    """Devolve as flags de uma ligação C++ com o startup da toolchain.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto.
    own_linker : bool
        True quando o projeto passa seu próprio linker script.

    Returns
    -------
    list of str
        `--specs=picolibcpp.specs`, que mantém `--crt0=` e liga
        `crtbegin.o` e `crtend.o` (eles registram os quadros de unwind),
        `--crt0=hosted` (para o retorno de `main` chamar `exit`),
        `--no-gc-sections`, como fazem as flags C da picolibc, e o
        linker script da picolibc para C++, a menos que `own_linker`.
    """
    del toolchain_cfg
    return [
        f"--specs={CXX_SPECS}",
        "--crt0=hosted",
        "-Wl,--no-gc-sections",
        *([] if own_linker else ["-T", CXX_LINKER_SCRIPT]),
    ]


@functools.cache
def _driver_answer(gcc: str, march: str, abi: str, query: str) -> str:
    """Faz ao driver uma pergunta `-print-*` sobre uma variante.

    Parameters
    ----------
    gcc : str
        O binário do gcc.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    query : str
        A opção que pergunta, como `-print-multi-directory`.

    Returns
    -------
    str
        O que o driver imprime, sem os espaços das pontas.
    """
    done = run_tool(
        [
            gcc,
            f"-march={march}",
            f"-mabi={abi}",
            "--specs=picolibc.specs",
            query,
        ],
        check=True,
        capture_output=True,
        text=True,
        allowed=allow_only(gcc),
        timeout=NO_LIMIT,
    )
    return done.stdout.strip()


def library_is_of_variant(found: str, multidir: str) -> bool:
    """Informa se a `libstdc++.a` encontrada é a da variante.

    O driver procura uma biblioteca primeiro na pasta da variante e
    depois em todas as outras, então uma toolchain construída com
    `libstdc++` só para a variante padrão ainda imprime um caminho para
    qualquer outra, e essa biblioteca ligaria o código errado.

    Parameters
    ----------
    found : str
        O que `-print-file-name=libstdc++.a` imprimiu: um caminho, ou o
        nome sozinho quando o driver não encontra nada.
    multidir : str
        O que `-print-multi-directory` imprimiu: a pasta da variante sob
        a pasta de bibliotecas, `.` para a padrão.

    Returns
    -------
    bool
        True quando o arquivo existe e está na pasta da variante.
    """
    if not found or found == LIBSTDCXX:
        return False
    path = Path(os.path.normpath(found))
    if not path.is_file():
        return False
    return in_folder(path, multidir)


def require_libstdcxx(
    toolchain_cfg: dict[str, Any], march: str, abi: str
) -> None:
    """Falha com clareza quando falta a `libstdc++` de uma variante.

    Parameters
    ----------
    toolchain_cfg : dict of {str: Any}
        A seção `toolchain:` da configuração do projeto; precisa de
        `gcc`.
    march : str
        O valor de `-march` do teste.
    abi : str
        O valor de `-mabi` do teste.

    Raises
    ------
    CxxLibraryMissingError
        O driver não encontra `libstdc++.a` para `march` e `abi`. A
        toolchain tem de ser construída com ela para essa variante
        (senão uma fonte C++ pararia em `cannot find -lstdc++`, ou na
        falta de `bits/c++config.h`).
    """
    gcc = str(toolchain_cfg["gcc"])
    found = _driver_answer(gcc, march, abi, f"-print-file-name={LIBSTDCXX}")
    multidir = _driver_answer(gcc, march, abi, "-print-multi-directory")
    if not library_is_of_variant(found, multidir):
        raise CxxLibraryMissingError(
            f"toolchain.cxx is true but the toolchain has no {LIBSTDCXX} "
            f"for the variant -march={march} -mabi={abi} "
            f"(folder {multidir}): the toolchain must be built with "
            f"libstdc++ for it"
        )
