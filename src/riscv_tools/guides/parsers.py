"""Leitores da saída que as ferramentas dos guias imprimem."""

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
    """Separa o código de uma mensagem do texto dela.

    Parameters
    ----------
    text : str
        O que vem depois de `path:line:col:` na linha de uma ferramenta.

    Returns
    -------
    tuple of str and str
        O código e a mensagem; o código é vazio quando a linha não tem.
        A palavra de severidade antes do texto é descartada.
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
    """Lê linhas no formato `path:line:col: message`.

    Parameters
    ----------
    text : str
        A saída da ferramenta.

    Returns
    -------
    list of Finding
        Um achado para cada linha que tem o formato.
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
    """Lê os locais `--> path:line` do formatador do Ruff.

    Parameters
    ----------
    text : str
        A saída de `ruff format --check`.

    Returns
    -------
    list of Finding
        Um achado para cada arquivo que mudaria.
    """
    return [
        Finding(m["path"], int(m["line"]), "format", "would be reformatted")
        for m in map(_ARROW.match, text.splitlines())
        if m
    ]


def ruff_json(text: str) -> list[Finding]:
    """Lê a lista JSON de `ruff check --output-format=json`.

    Parameters
    ----------
    text : str
        A saída da ferramenta.

    Returns
    -------
    list of Finding
        Um achado por diagnóstico; vazia quando o texto não é JSON.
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
    """Lê o JSON de `pyright --outputjson`.

    Parameters
    ----------
    text : str
        A saída da ferramenta.

    Returns
    -------
    list of Finding
        Um achado para cada erro ou aviso; vazia quando o texto não é
        JSON.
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
    """Lê as linhas `ERROR path:line:col-col: message [code]`.

    Parameters
    ----------
    text : str
        A saída de `pyrefly check --output-format min-text`.

    Returns
    -------
    list of Finding
        Um achado para cada linha de erro.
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
    """Lê as entradas de duas linhas do pydocstyle.

    Parameters
    ----------
    text : str
        A saída da ferramenta, com uma linha `path:line in ...` e,
        abaixo, uma linha recuada `D103: message`.

    Returns
    -------
    list of Finding
        Um achado para cada entrada.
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
    """Monta o leitor de uma saída com um arquivo por linha.

    Parameters
    ----------
    message : str
        O que há de errado com cada arquivo listado.
    code : str
        O código dado a cada achado.
    prefix : str
        O começo das linhas que nomeiam um arquivo; as outras linhas são
        puladas. Vazio quando toda linha nomeia um.

    Returns
    -------
    Parser
        Um leitor que transforma toda linha não vazia em achado.
    """

    def read(text: str) -> list[Finding]:
        """Transforma cada linha da saída num achado.

        Parameters
        ----------
        text : str
            A saída da ferramenta.

        Returns
        -------
        list of Finding
            Um achado para cada arquivo nomeado.
        """
        return [
            Finding(line.strip().removeprefix("Changed "), 0, code, message)
            for line in text.splitlines()
            if line.strip() and line.startswith(prefix)
        ]

    return read


def dart_analyze_lines(text: str) -> list[Finding]:
    """Lê as linhas `severity - path:line:col - message - code`.

    Parameters
    ----------
    text : str
        A saída de `dart analyze`.

    Returns
    -------
    list of Finding
        Um achado para cada diagnóstico.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_DART_ANALYZE.match, text.splitlines())
        if m
    ]


def hadolint_lines(text: str) -> list[Finding]:
    """Lê as linhas `path:line CODE level: message` do hadolint.

    Parameters
    ----------
    text : str
        A saída de `hadolint --no-color`.

    Returns
    -------
    list of Finding
        Um achado para cada linha com o formato.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_HADOLINT.match, text.splitlines())
        if m
    ]


def vsg_lines(text: str) -> list[Finding]:
    """Lê as linhas `ERROR: path(line)rule -- message` do VSG.

    Parameters
    ----------
    text : str
        A saída de `vsg -of syntastic`.

    Returns
    -------
    list of Finding
        Um achado para cada linha de erro.
    """
    return [
        Finding(m["path"], int(m["line"]), m["code"], m["text"])
        for m in map(_VSG.match, text.splitlines())
        if m
    ]


def cargo_diff_lines(text: str) -> list[Finding]:
    """Lê os cabeçalhos `Diff in path:line:` de `cargo fmt --check`.

    Parameters
    ----------
    text : str
        A saída da ferramenta.

    Returns
    -------
    list of Finding
        Um achado para cada trecho.
    """
    return [
        Finding(m["path"], int(m["line"]), "format", "would be reformatted")
        for m in map(_CARGO_DIFF.match, text.splitlines())
        if m
    ]


def raw_tail(text: str) -> list[Finding]:
    """Guarda as últimas linhas de uma saída que nenhum leitor entendeu.

    Parameters
    ----------
    text : str
        A saída da ferramenta.

    Returns
    -------
    list of Finding
        Um achado sem arquivo com as últimas linhas da saída.
    """
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    tail = " | ".join(lines[-_RAW_LINES:]) or "failed without output"
    return [Finding("", 0, "exit", tail)]
