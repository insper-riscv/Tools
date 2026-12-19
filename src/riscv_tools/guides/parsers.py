"""Readers of the output that the tools of the guides print."""

import json
import re
from typing import Any, cast

from riscv_tools.guides.model import Finding, Parser

_Json = dict[str, Any]
_COLON = re.compile(
    r"^(?P<path>[^\s:][^:\n]*?):(?P<line>\d+)(?::\d+)?(?:-\d+)?:?\s+"
    r"(?P<rest>\S.*)$"
)
_LEADING_CODE = re.compile(
    r"^(?P<code>[A-Za-z]{1,12}\d{1,5})\b:?\s*(?P<text>.*)"
)
_TRAILING_CODE = re.compile(r"^(?P<text>.*?)\s*\[(?P<code>[\w.-]+)\]$")
_LEVEL = re.compile(r"^(?:error|warning|note|info)\b:?\s*", re.IGNORECASE)
_ARROW = re.compile(r"^\s*--> (?P<path>[^:\n]+):(?P<line>\d+)")
_PYREFLY = re.compile(
    r"^(?:ERROR|WARN)\s+(?P<path>[^:\n]+):(?P<line>\d+):\d+(?:-\d+)?:\s+"
    r"(?P<rest>.*)$"
)
_PYDOCSTYLE_HEAD = re.compile(
    r"^(?P<path>[^:\n]+):(?P<line>\d+)\s+(?:at|in)\b"
)
_PYDOCSTYLE_BODY = re.compile(r"^\s+(?P<code>D\d{3}):\s*(?P<text>.*)$")
_DART_ANALYZE = re.compile(
    r"^\s*(?:error|warning|info)\s+-\s+(?P<path>.+?):(?P<line>\d+):\d+\s+-\s+"
    r"(?P<text>.*?)\s+-\s+(?P<code>\w+)\s*$"
)
_HADOLINT = re.compile(
    r"^(?P<path>[^:\n]+):(?P<line>\d+)\s+(?P<code>\w+)\s+"
    r"(?:error|warning|info|style):\s*(?P<text>.*)$"
)
_VSG = re.compile(
    r"^ERROR:\s+(?P<path>.+?)\((?P<line>\d+)\)(?P<code>\w+)\s+--\s+"
    r"(?P<text>.*)$"
)
_CARGO_DIFF = re.compile(r"^Diff in (?P<path>.+?):(?P<line>\d+):?\s*$")
_RAW_LINES = 5


def split_code(text: str) -> tuple[str, str]:
    """Separate a message code from the text of a message.

    Parameters
    ----------
    text : str
        What follows `path:line:col:` in a line of a tool.

    Returns
    -------
    tuple of str and str
        The code and the message; the code is empty when the line has
        none. A severity word before the text is dropped.
    """
    text = _LEVEL.sub("", text.strip())
    trailing = _TRAILING_CODE.match(text)
    if trailing:
        return trailing["code"], trailing["text"]
    leading = _LEADING_CODE.match(text)
    if leading:
        return leading["code"], leading["text"]
    return "", text


def colon_lines(text: str) -> list[Finding]:
    """Read lines in the `path:line:col: message` shape.

    Parameters
    ----------
    text : str
        The output of the tool.

    Returns
    -------
    list of Finding
        One finding for each line that has the shape.
    """
    found: list[Finding] = []
    for line in text.splitlines():
        match = _COLON.match(line)
        if match:
            code, message = split_code(match["rest"])
            found.append(
                Finding(match["path"], int(match["line"]), code, message)
            )
    return found


def arrow_lines(text: str) -> list[Finding]:
    """Read the `--> path:line` locations of the Ruff formatter.

    Parameters
    ----------
    text : str
        The output of `ruff format --check`.

    Returns
    -------
    list of Finding
        One finding for each file that would change.
    """
    return [
        Finding(m["path"], int(m["line"]), "format", "would be reformatted")
        for m in map(_ARROW.match, text.splitlines())
        if m
    ]


def ruff_json(text: str) -> list[Finding]:
    """Read the JSON list of `ruff check --output-format=json`.

    Parameters
    ----------
    text : str
        The output of the tool.

    Returns
    -------
    list of Finding
        One finding for each diagnostic; empty when the text is not
        JSON.
    """
    try:
        data = cast("list[_Json]", json.loads(text))
    except ValueError:
        return []
    return [
        Finding(
            str(item["filename"]),
            int(item["location"]["row"]),
            str(item["code"] or ""),
            str(item["message"]),
        )
        for item in data
    ]


def pyright_json(text: str) -> list[Finding]:
    """Read the JSON of `pyright --outputjson`.

    Parameters
    ----------
    text : str
        The output of the tool.

    Returns
    -------
    list of Finding
        One finding for each error or warning; empty when the text is
        not JSON.
    """
    try:
        data = cast("_Json", json.loads(text))
    except ValueError:
        return []
    return [
        Finding(
            str(item["file"]),
            int(item["range"]["start"]["line"]) + 1,
            str(item.get("rule", "")),
            str(item["message"]),
        )
        for item in data.get("generalDiagnostics", [])
        if item["severity"] in ("error", "warning")
    ]


def pyrefly_lines(text: str) -> list[Finding]:
    """Read the `ERROR path:line:col-col: message [code]` lines.

    Parameters
    ----------
    text : str
        The output of `pyrefly check --output-format min-text`.

    Returns
    -------
    list of Finding
        One finding for each error line.
    """
    found: list[Finding] = []
    for line in text.splitlines():
        match = _PYREFLY.match(line)
        if match:
            code, message = split_code(match["rest"])
            found.append(
                Finding(match["path"], int(match["line"]), code, message)
            )
    return found


def pydocstyle_lines(text: str) -> list[Finding]:
    """Read the two-line entries of pydocstyle.

    Parameters
    ----------
    text : str
        The output of the tool: a `path:line in ...` line and, below it,
        an indented `D103: message` line.

    Returns
    -------
    list of Finding
        One finding for each entry.
    """
    found: list[Finding] = []
    path = ""
    line_no = 0
    for line in text.splitlines():
        opening = _PYDOCSTYLE_HEAD.match(line)
        body = _PYDOCSTYLE_BODY.match(line)
        if opening:
            path, line_no = opening["path"], int(opening["line"])
        elif body and path:
            found.append(Finding(path, line_no, body["code"], body["text"]))
            path = ""
    return found


def listed_files(message: str, code: str, prefix: str = "") -> Parser:
    """Build a reader for a tool that prints one file per line.

    Parameters
    ----------
    message : str
        What is wrong with each listed file.
    code : str
        The code to give to each finding.
    prefix : str
        What starts the lines that name a file; the other lines are
        skipped. Empty when every line names one.

    Returns
    -------
    Parser
        A parser that turns every non-empty line into a finding.
    """

    def read(text: str) -> list[Finding]:
        """Turn each line of the output into a finding.

        Parameters
        ----------
        text : str
            The output of the tool.

        Returns
        -------
        list of Finding
            One finding for each file named.
        """
        return [
            Finding(line.strip().removeprefix("Changed "), 0, code, message)
            for line in text.splitlines()
            if line.strip() and line.startswith(prefix)
        ]

    return read


def dart_analyze_lines(text: str) -> list[Finding]:
    """Read the `severity - path:line:col - message - code` lines.

    Parameters
    ----------
    text : str
        The output of `dart analyze`.

    Returns
    -------
    list of Finding
        One finding for each diagnostic.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_DART_ANALYZE.match, text.splitlines())
        if m
    ]


def hadolint_lines(text: str) -> list[Finding]:
    """Read the `path:line CODE level: message` lines of hadolint.

    Parameters
    ----------
    text : str
        The output of `hadolint --no-color`.

    Returns
    -------
    list of Finding
        One finding for each line of the shape.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_HADOLINT.match, text.splitlines())
        if m
    ]


def vsg_lines(text: str) -> list[Finding]:
    """Read the `ERROR: path(line)rule -- message` lines of the VSG.

    Parameters
    ----------
    text : str
        The output of `vsg -of syntastic`.

    Returns
    -------
    list of Finding
        One finding for each error line.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_VSG.match, text.splitlines())
        if m
    ]


def cargo_diff_lines(text: str) -> list[Finding]:
    """Read the `Diff in path:line:` headers of `cargo fmt --check`.

    Parameters
    ----------
    text : str
        The output of the tool.

    Returns
    -------
    list of Finding
        One finding for each hunk.
    """
    return [
        Finding(m["path"], int(m["line"]), "format", "would be reformatted")
        for m in map(_CARGO_DIFF.match, text.splitlines())
        if m
    ]


def raw_tail(text: str) -> list[Finding]:
    """Keep the last lines of an output that no parser could read.

    Parameters
    ----------
    text : str
        The output of the tool.

    Returns
    -------
    list of Finding
        One finding without a file with the last lines of the output.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    tail = " | ".join(lines[-_RAW_LINES:]) or "failed without output"
    return [Finding("", 0, "exit", tail)]
