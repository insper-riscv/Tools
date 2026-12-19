"""Judge the libraries that the GCC picks for a request."""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.multilib.arch import Arch, ordered
from riscv_tools.multilib.objects import ObjectInfo
from riscv_tools.multilib.toolchain import RefusedError, Toolchain

# As bibliotecas sem as quais nenhum programa liga, e as só do C++.
C_LIBRARIES = ("libc.a", "libm.a", "libgcc.a", "crt0.o")
CXX_LIBRARIES = ("libstdc++.a", "libsupc++.a")
ROOT = "."
# A libgcc vem de todas as variantes; o resto o libs-build gera.
_ALWAYS_PREBUILT = "libgcc.a"


@dataclass(frozen=True)
class Finding:
    """One thing the check says about a request.

    Parameters
    ----------
    severity : str
        `error`, `warning` or `note`.
    code : str
        The code of the rule.
    message : str
        What was found.
    """

    severity: str
    code: str
    message: str


@dataclass(frozen=True)
class Library:
    """One library file that the GCC picks, and what it records.

    Parameters
    ----------
    name : str
        The file name asked for, such as `libc.a`.
    path : Path
        The file found.
    objects : int
        How many ELF objects it has.
    without_arch : int
        How many of them record no architecture.
    extensions : frozenset of str
        The union of the extensions of the objects.
    abis : frozenset of str
        The ABIs of the headers.
    widths : frozenset of int
        The ELF classes, 32 or 64.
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
    """What the check found for one `-march` and `-mabi`.

    Parameters
    ----------
    march : str
        The `-march` asked for.
    abi : str
        The `-mabi` asked for.
    canonical : str
        The architecture as the compiler expands it; empty when refused.
    multilib : str
        The library folder; empty when refused.
    libraries : tuple of Library
        The files read.
    unused : tuple of str
        Extensions of the request that no library uses.
    findings : tuple of Finding
        The findings.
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
        """Tell whether no finding is an error.

        Returns
        -------
        bool
            True when the libraries serve the request.
        """
        return all(found.severity != "error" for found in self.findings)


def summarize(name: str, path: Path, objects: list[ObjectInfo]) -> Library:
    """Join what the objects of one library record.

    Parameters
    ----------
    name : str
        The file name asked for.
    path : Path
        The file.
    objects : list of ObjectInfo
        Its objects.

    Returns
    -------
    Library
        The union of what they record.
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


def _to_generate(name: str, path: Path | None, folder: str) -> bool:
    """Tell whether a library of the variant has to be generated.

    Parameters
    ----------
    name : str
        The file name asked for.
    path : Path or None
        What the driver found.
    folder : str
        The library folder of the variant.

    Returns
    -------
    bool
        True when the image has no file of the variant: the driver
        found nothing, or the one of another folder.
    """
    if name == _ALWAYS_PREBUILT:
        return False
    if path is None:
        return True
    return folder not in ("", ROOT) and not (
        path.parent.as_posix().endswith(folder)
    )


def _libraries(
    toolchain: Toolchain, march: str, abi: str, generated: str | None
) -> tuple[list[Library], list[Finding]]:
    """Read the files the GCC picks, and report the ones missing.

    Parameters
    ----------
    toolchain : Toolchain
        The toolchain.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.
    generated : str or None
        The folder of the variant when `libs-build` can generate the
        libraries the image lacks; None without the generator.

    Returns
    -------
    tuple of (list of Library, list of Finding)
        The files read and a finding per file that is not there.
    """
    read: list[Library] = []
    missing: list[Finding] = []
    absent: list[str] = []
    for name in (*C_LIBRARIES, *CXX_LIBRARIES):
        path = toolchain.library(march, abi, name)
        if generated is not None and _to_generate(name, path, generated):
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
    """List library names in a message.

    Parameters
    ----------
    libraries : iterable of Library
        The libraries.

    Returns
    -------
    str
        The names, comma separated.
    """
    return ", ".join(library.name for library in libraries)


def _width_findings(libraries: list[Library], xlen: int) -> Iterable[Finding]:
    """Report libraries of the other width.

    Parameters
    ----------
    libraries : list of Library
        The libraries.
    xlen : int
        The width of the request.

    Yields
    ------
    Finding
        One `wrong-width` when some library has another width.
    """
    wrong = [library for library in libraries if library.widths - {xlen}]
    if wrong:
        yield Finding(
            "error",
            "wrong-width",
            f"the request has {xlen} bits and {_names(wrong)} do not",
        )


def _abi_findings(libraries: list[Library], abi: str) -> Iterable[Finding]:
    """Report libraries built for another ABI.

    Parameters
    ----------
    libraries : list of Library
        The libraries.
    abi : str
        The `-mabi` of the request.

    Yields
    ------
    Finding
        One `abi-mismatch` when some object records another ABI.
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
    """Report libraries that use extensions the request lacks.

    Parameters
    ----------
    libraries : list of Library
        The libraries.
    names : frozenset of str
        The extensions of the request.

    Yields
    ------
    Finding
        One `extra-extension` naming the extensions and the libraries.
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
    """Report libraries whose architecture cannot be read.

    Parameters
    ----------
    libraries : list of Library
        The libraries.

    Yields
    ------
    Finding
        An error for a file with no attribute at all, so that what
        cannot be checked does not pass, and a note for a file where
        only some objects lack it or with no object (no code).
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
    """List the variants that would serve a request better.

    Parameters
    ----------
    toolchain : Toolchain
        The toolchain.
    request : ObjectInfo
        The probe object of the request.
    pair : tuple of (str, str)
        The `-march` and `-mabi` asked for.
    default : Arch
        The architecture of the default library.

    Returns
    -------
    list of str
        The `-march` of each variant of the same width and ABI that uses
        nothing the request lacks and something the default one does
        not have.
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
    """Report a silent fall back to the default library.

    Parameters
    ----------
    toolchain : Toolchain
        The toolchain.
    request : ObjectInfo
        The probe object of the request.
    pair : tuple of (str, str)
        The `-march` and `-mabi` asked for.
    multilib : str
        The library folder picked.

    Yields
    ------
    Finding
        One `root-fallback` when the folder is the default one and the
        default library is not the right one: it has another width or
        ABI, or some variant would serve the request better.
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
    """List the extensions of the request that no library uses.

    Parameters
    ----------
    libraries : list of Library
        The libraries.
    names : frozenset of str
        The extensions of the request.

    Returns
    -------
    list of str
        The names, ordered.
    """
    used = frozenset[str]().union(*(lib.extensions for lib in libraries))
    return ordered(names - used) if used else []


def check_request(
    toolchain: Toolchain, march: str, abi: str, generator: bool = False
) -> Result:
    """Check the libraries the GCC picks for a `-march` and `-mabi`.

    Parameters
    ----------
    toolchain : Toolchain
        The toolchain.
    march : str
        The `-march` value.
    abi : str
        The `-mabi` value.
    generator : bool, optional
        True when `libs-build` and its sources are there, so a variant
        without prebuilt libraries is served too.

    Returns
    -------
    Result
        The library folder, the files read and the findings.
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
