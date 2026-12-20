"""Julga as bibliotecas que o GCC escolhe para um pedido."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.multilib.arch import Arch, ordered
from riscv_tools.multilib.objects import ObjectInfo
from riscv_tools.multilib.toolchain import RefusedError, Toolchain, in_folder

# As bibliotecas sem as quais nenhum programa liga, e as só do C++.
C_LIBRARIES = ("libc.a", "libm.a", "libgcc.a", "crt0.o")
CXX_LIBRARIES = ("libstdc++.a", "libsupc++.a")
ROOT = "."


@dataclass(frozen=True)
class Finding:
    """Uma coisa que a conferência diz sobre um pedido.

    Parameters
    ----------
    severity : str
        `error`, `warning` ou `note`.
    code : str
        O código da regra.
    message : str
        O que foi achado.
    """

    severity: str
    code: str
    message: str


@dataclass(frozen=True)
class Library:
    """Um arquivo de biblioteca que o GCC escolhe, e o que ele registra.

    Parameters
    ----------
    name : str
        O nome de arquivo pedido, como `libc.a`.
    path : Path
        O arquivo achado.
    objects : int
        Quantos objetos ELF ele tem.
    without_arch : int
        Quantos deles não registram arquitetura.
    extensions : frozenset of str
        A união das extensões dos objetos.
    abis : frozenset of str
        As ABIs dos cabeçalhos.
    widths : frozenset of int
        As classes ELF, 32 ou 64.
    """

    name: str
    path: Path
    objects: int
    without_arch: int
    extensions: frozenset[str]
    abis: frozenset[str]
    widths: frozenset[int]


@dataclass(frozen=True)
class Result:
    """O que a conferência achou para um `-march` e um `-mabi`.

    Parameters
    ----------
    march : str
        O `-march` pedido.
    abi : str
        O `-mabi` pedido.
    canonical : str
        A arquitetura como o compilador a expande. Vazia quando
        recusada.
    multilib : str
        A pasta de bibliotecas. Vazia quando recusada.
    libraries : tuple of Library
        Os arquivos lidos.
    unused : tuple of str
        Extensões do pedido que nenhuma biblioteca usa.
    findings : tuple of Finding
        Os achados.
    """

    march: str
    abi: str
    canonical: str = ""
    multilib: str = ""
    libraries: tuple[Library, ...] = ()
    unused: tuple[str, ...] = ()
    findings: tuple[Finding, ...] = ()

    @property
    def ok(self) -> bool:
        """Diz se nenhum achado é um erro.

        Returns
        -------
        bool
            True quando as bibliotecas atendem ao pedido.
        """
        return all(found.severity != "error" for found in self.findings)


def summarize(name: str, path: Path, objects: list[ObjectInfo]) -> Library:
    """Junta o que os objetos de uma biblioteca registram.

    Parameters
    ----------
    name : str
        O nome de arquivo pedido.
    path : Path
        O arquivo.
    objects : list of ObjectInfo
        Os objetos dele.

    Returns
    -------
    Library
        A união do que eles registram.
    """
    archs = [info.arch for info in objects if info.arch is not None]
    return Library(
        name=name,
        path=path,
        objects=len(objects),
        without_arch=len(objects) - len(archs),
        extensions=frozenset[str]().union(*(arch.names for arch in archs)),
        abis=frozenset(info.abi for info in objects),
        widths=frozenset(info.xlen for info in objects),
    )


def _to_generate(path: Path | None, folder: str) -> bool:
    """Diz se uma biblioteca da variante precisa ser gerada.

    Parameters
    ----------
    path : Path or None
        O que o driver achou.
    folder : str
        A pasta de bibliotecas da variante.

    Returns
    -------
    bool
        True quando a imagem não tem arquivo da variante, ou seja, o
        driver não achou nada ou achou o de outra pasta.
    """
    if path is None:
        return True
    return not in_folder(path, folder)


def _libraries(
    toolchain: Toolchain, march: str, abi: str, generated: str | None
) -> tuple[list[Library], list[Finding]]:
    """Lê os arquivos que o GCC escolhe e relata os que faltam.

    Parameters
    ----------
    toolchain : Toolchain
        A toolchain.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    generated : str or None
        A pasta da variante quando o `libs-build` pode gerar as
        bibliotecas que faltam na imagem. É None sem o gerador.

    Returns
    -------
    tuple of (list of Library, list of Finding)
        Os arquivos lidos e um achado por arquivo que não está lá.
    """
    read: list[Library] = []
    missing: list[Finding] = []
    absent: list[str] = []
    for name in (*C_LIBRARIES, *CXX_LIBRARIES):
        path = toolchain.library(march, abi, name)
        if generated is not None and _to_generate(path, generated):
            absent.append(name)
        elif path is None:
            severity = "error" if name in C_LIBRARIES else "warning"
            missing.append(
                Finding(severity, "library-missing", f"{name} is not found")
            )
        else:
            read.append(summarize(name, path, toolchain.objects(path)))
    if absent:
        missing.append(
            Finding(
                "note",
                "library-generated",
                f"{', '.join(absent)} not prebuilt: libs-build generates them",
            )
        )
    return read, missing


def _names(libraries: Iterable[Library]) -> str:
    """Lista nomes de biblioteca numa mensagem.

    Parameters
    ----------
    libraries : iterable of Library
        As bibliotecas.

    Returns
    -------
    str
        Os nomes, separados por vírgulas.
    """
    return ", ".join(library.name for library in libraries)


def _width_findings(libraries: list[Library], xlen: int) -> Iterable[Finding]:
    """Relata bibliotecas da outra largura.

    Parameters
    ----------
    libraries : list of Library
        As bibliotecas.
    xlen : int
        A largura do pedido.

    Yields
    ------
    Finding
        Um `wrong-width` quando alguma biblioteca tem outra largura.
    """
    wrong = [library for library in libraries if library.widths - {xlen}]
    if wrong:
        yield Finding(
            "error",
            "wrong-width",
            f"the request has {xlen} bits and {_names(wrong)} do not",
        )


def _abi_findings(libraries: list[Library], abi: str) -> Iterable[Finding]:
    """Relata bibliotecas construídas para outra ABI.

    Parameters
    ----------
    libraries : list of Library
        As bibliotecas.
    abi : str
        O `-mabi` do pedido.

    Yields
    ------
    Finding
        Um `abi-mismatch` quando algum objeto registra outra ABI.
    """
    wrong = [library for library in libraries if library.abis - {abi}]
    if wrong:
        recorded = frozenset[str]().union(*(lib.abis for lib in wrong))
        found = sorted(recorded - {abi})
        yield Finding(
            "error",
            "abi-mismatch",
            f"{_names(wrong)} were built for {', '.join(found)}, not {abi}",
        )


def _extra_findings(
    libraries: list[Library], names: frozenset[str]
) -> Iterable[Finding]:
    """Relata bibliotecas que usam extensões que o pedido não tem.

    Parameters
    ----------
    libraries : list of Library
        As bibliotecas.
    names : frozenset of str
        As extensões do pedido.

    Yields
    ------
    Finding
        Um `extra-extension` que nomeia as extensões e as bibliotecas.
    """
    wrong = [library for library in libraries if library.extensions - names]
    if wrong:
        extra = frozenset[str]().union(*(w.extensions for w in wrong)) - names
        yield Finding(
            "error",
            "extra-extension",
            f"{_names(wrong)} use {', '.join(ordered(extra))}, which the "
            "request does not have",
        )


def _attribute_findings(libraries: list[Library]) -> Iterable[Finding]:
    """Relata bibliotecas cuja arquitetura não pode ser lida.

    Parameters
    ----------
    libraries : list of Library
        As bibliotecas.

    Yields
    ------
    Finding
        Um erro para um arquivo sem atributo algum, para que o que não
        pode ser conferido não passe, e uma nota para um arquivo em que
        só alguns objetos não o têm ou que não tem objeto algum (sem
        código).
    """
    for library in libraries:
        if not library.objects:
            yield Finding(
                "note", "empty-library", f"{library.name} has no object"
            )
        elif library.without_arch == library.objects:
            yield Finding(
                "error",
                "no-arch-attribute",
                f"{library.name} records no architecture "
                "(Tag_RISCV_arch), so it cannot be checked",
            )
        elif library.without_arch:
            yield Finding(
                "note",
                "partial-arch-attribute",
                f"{library.name}: {library.without_arch} of "
                f"{library.objects} objects record no architecture",
            )


def _better_variants(
    toolchain: Toolchain,
    request: ObjectInfo,
    pair: tuple[str, str],
    default: Arch,
) -> list[str]:
    """Lista as variantes que atenderiam melhor um pedido.

    Parameters
    ----------
    toolchain : Toolchain
        A toolchain.
    request : ObjectInfo
        O objeto de sondagem do pedido.
    pair : tuple of (str, str)
        O `-march` e o `-mabi` pedidos.
    default : Arch
        A arquitetura da biblioteca padrão.

    Returns
    -------
    list of str
        O `-march` de cada variante de mesma largura e ABI que não usa
        nada que falte ao pedido e usa algo que a padrão não tem.
    """
    march, abi = pair
    wanted = request.arch.names if request.arch else frozenset[str]()
    return [
        arch.text
        for arch, built_for in toolchain.variants(march, abi)
        if built_for == abi
        and arch.xlen == request.xlen
        and arch.names <= wanted
        and arch.names - default.names
    ]


def _root_findings(
    toolchain: Toolchain,
    request: ObjectInfo,
    pair: tuple[str, str],
    multilib: str,
) -> Iterable[Finding]:
    """Relata um recuo silencioso para a biblioteca padrão.

    Parameters
    ----------
    toolchain : Toolchain
        A toolchain.
    request : ObjectInfo
        O objeto de sondagem do pedido.
    pair : tuple of (str, str)
        O `-march` e o `-mabi` pedidos.
    multilib : str
        A pasta de bibliotecas escolhida.

    Yields
    ------
    Finding
        Um `root-fallback` quando a pasta é a padrão e a biblioteca
        padrão não é a certa, porque tem outra largura ou ABI ou porque
        alguma variante atenderia melhor o pedido.
    """
    default = toolchain.probe()
    if multilib != ROOT or default.arch is None:
        return
    abi = pair[1]
    if (request.xlen, abi) != (default.xlen, default.abi):
        reason = "it has another width or ABI than the request"
    else:
        better = _better_variants(toolchain, request, pair, default.arch)
        if not better:
            return
        reason = f"{max(better, key=len)} would serve it better"
    yield Finding(
        "error",
        "root-fallback",
        "the GCC silently uses the default library "
        f"({default.arch.text}, {default.abi}), and {reason}",
    )


def _unused(libraries: list[Library], names: frozenset[str]) -> list[str]:
    """Lista as extensões do pedido que nenhuma biblioteca usa.

    Parameters
    ----------
    libraries : list of Library
        As bibliotecas.
    names : frozenset of str
        As extensões do pedido.

    Returns
    -------
    list of str
        Os nomes, ordenados.
    """
    used = frozenset[str]().union(*(lib.extensions for lib in libraries))
    return ordered(names - used) if used else []


def check_request(
    toolchain: Toolchain, march: str, abi: str, generator: bool = False
) -> Result:
    """Confere as bibliotecas do GCC para um `-march` e um `-mabi`.

    Parameters
    ----------
    toolchain : Toolchain
        A toolchain.
    march : str
        O valor de `-march`.
    abi : str
        O valor de `-mabi`.
    generator : bool, optional
        True quando o `libs-build` e os fontes dele estão presentes, de
        modo que uma variante sem bibliotecas prontas também é atendida.

    Returns
    -------
    Result
        A pasta de bibliotecas, os arquivos lidos e os achados.
    """
    try:
        request = toolchain.probe(march, abi)
        multilib = toolchain.multidir(march, abi)
    except RefusedError as error:
        refused = Finding("error", "march-refused", str(error))
        return Result(march, abi, findings=(refused,))
    if request.arch is None:
        raise ValueError("the probe object records no architecture")
    libraries, findings = _libraries(
        toolchain, march, abi, multilib if generator else None
    )
    names = request.arch.names
    findings += _root_findings(toolchain, request, (march, abi), multilib)
    findings += _width_findings(libraries, request.xlen)
    findings += _abi_findings(libraries, abi)
    findings += _extra_findings(libraries, names)
    findings += _attribute_findings(libraries)
    unused = _unused(libraries, names)
    if unused:
        findings.append(
            Finding(
                "note",
                "unused-extension",
                f"the libraries do not use {', '.join(unused)}",
            )
        )
    return Result(
        march=march,
        abi=abi,
        canonical=request.arch.text,
        multilib=multilib,
        libraries=tuple(libraries),
        unused=tuple(unused),
        findings=tuple(findings),
    )
