"""Write the results of the check as text and as the JSON data."""

from typing import Any

from riscv_tools.multilib.arch import ordered
from riscv_tools.multilib.check import Library, Result

# Quantas origens o texto cita antes de resumir o resto.
_SHOWN_SOURCES = 3


def _sources_text(sources: list[str]) -> str:
    """Name the first sources of a request and count the others.

    Parameters
    ----------
    sources : list of str
        The sources.

    Returns
    -------
    str
        The text.
    """
    shown = ", ".join(sources[:_SHOWN_SOURCES])
    rest = len(sources) - _SHOWN_SOURCES
    return f"{shown} (+{rest})" if rest > 0 else shown


def text_report(results: list[tuple[Result, list[str]]]) -> str:
    """Write the results for a person.

    Parameters
    ----------
    results : list of tuple of (Result, list of str)
        Each result with the sources of its request.

    Returns
    -------
    str
        One block per request and a final count.
    """
    lines: list[str] = []
    for result, sources in results:
        status = "OK  " if result.ok else "FAIL"
        folder = result.multilib or "-"
        lines.append(f"{status} {result.march} / {result.abi} -> {folder}")
        lines.append(f"     from: {_sources_text(sources)}")
        lines += [
            f"     {found.severity}: [{found.code}] {found.message}"
            for found in result.findings
        ]
    failed = sum(not result.ok for result, _ in results)
    lines.append(f"{len(results)} request(s) checked, {failed} failed")
    return "\n".join(lines)


def _library_data(library: Library) -> dict[str, Any]:
    """Write one library as JSON data.

    Parameters
    ----------
    library : Library
        The library.

    Returns
    -------
    dict of {str: Any}
        The data.
    """
    return {
        "name": library.name,
        "path": str(library.path),
        "objects": library.objects,
        "objects_without_arch": library.without_arch,
        "extensions": ordered(library.extensions),
        "abis": sorted(library.abis),
    }


def result_data(result: Result, sources: list[str]) -> dict[str, Any]:
    """Write one result as JSON data.

    Parameters
    ----------
    result : Result
        The result.
    sources : list of str
        Where the request comes from.

    Returns
    -------
    dict of {str: Any}
        The data.
    """
    return {
        "march": result.march,
        "abi": result.abi,
        "canonical_arch": result.canonical or None,
        "multilib": result.multilib or None,
        "ok": result.ok,
        "sources": sources,
        "libraries": [_library_data(lib) for lib in result.libraries],
        "unused_extensions": list(result.unused),
        "findings": [
            {
                "severity": found.severity,
                "code": found.code,
                "message": found.message,
            }
            for found in result.findings
        ],
    }
