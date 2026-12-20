"""As regras do guia de Markdown que um programa consegue conferir."""

import re
from collections.abc import Iterator
from typing import NamedTuple

EM_DASH = "\u2014"
_FENCE = re.compile(r"^(?P<mark>`{3,}|~{3,})(?P<info>.*)$")
_HEADING = re.compile(r"^(?P<hashes>#{2,3})\s+(?P<text>.*)$")
_NUMBER = re.compile(r"^(?P<top>\d+)\.(?:(?P<sub>\d+)\.)?\s")
_INLINE_CODE = re.compile(r"`[^`\n]*`")
_LINK_TARGET = re.compile(r"\]\([^)\n]*\)")
_URL = re.compile(r"(?:https?|ftp)://\S+|<[^>\n]+>")
_TIME = re.compile(r"\d:\d")
_BOLD_LABEL = re.compile(
    r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?\*\*[^*\n]+(?::\*\*|\*\*:)"
)
_CODE_SPAN = re.compile(r"`[^`]*`")
_BLOCK_START = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\||<)")
_ALONE = re.compile(r"^\s*(?:#{1,6}\s|\||<)")
_TITLE = re.compile(r"^#\s")
_LICENSE_LINK = re.compile(r"\]\([^)\s]*LICENSE[^)\s]*\)")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
_SENTENCE_END = re.compile(r"[.!?;]\s+")
_SELECTOR = "\U0001f310 ["
_PORTUGUESE = "[Portugu"
_ENGLISH = "[English]"
_TOP_LINES = 6
_TOP_LEVEL = 2


class Problem(NamedTuple):
    """Uma regra que uma linha de um arquivo quebra.

    Attributes
    ----------
    line : int
        A linha, contada a partir de 1. Vale 0 para o arquivo como um
        todo.
    rule : str
        O nome da regra.
    message : str
        O que está errado.
    """

    line: int
    rule: str
    message: str


def _walk(text: str) -> Iterator[tuple[int, str, str | None]]:
    """Percorre as linhas e separa prosa, aberturas de bloco e código.

    Um bloco fecha com uma cerca do mesmo caractere, pelo menos tão
    longa quanto a que o abriu e sem linguagem (CommonMark).

    Yields
    ------
    tuple of int, str and str or None
        O número da linha, a linha e o que ela é. Vale None para prosa e
        a linguagem para uma abertura de bloco. As linhas de código não
        são entregues.
    """
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        match = _FENCE.match(line.strip())
        if fence:
            if match and match["mark"].startswith(fence) and not match["info"]:
                fence = ""
        elif match:
            fence = match["mark"]
            yield number, line, match["info"].strip()
        else:
            yield number, line, None


def prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """Percorre as linhas de um documento que estão fora de código.

    Parameters
    ----------
    text : str
        O documento.

    Yields
    ------
    tuple of int and str
        O número da linha, a partir de 1, e a linha.
    """
    for number, line, info in _walk(text):
        if info is None:
            yield number, line


def check_em_dash(text: str) -> list[Problem]:
    """Acha os travessões fora de código.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema para cada linha com o caractere.
    """
    return [
        Problem(number, "no-em-dash", "em dash outside code")
        for number, line in prose_lines(text)
        if EM_DASH in _INLINE_CODE.sub("", line)
    ]


def _plain(text: str) -> str:
    """Tira de um texto o que a regra do dois-pontos não conta.

    Parameters
    ----------
    text : str
        Um bloco de prosa ou uma linha de tabela.

    Returns
    -------
    str
        O texto sem código em linha, destinos de link, URLs e horários,
        com o mesmo número de linhas.
    """
    text = _CODE_SPAN.sub(lambda m: "\n" * m.group().count("\n"), text)
    text = _LINK_TARGET.sub("]", text)
    text = _URL.sub("", text)
    return _TIME.sub("0", text)


def _blocks(text: str) -> Iterator[list[tuple[int, str]]]:
    """Agrupa as linhas de prosa que são um parágrafo ou item de lista.

    Uma linha em branco, uma cerca, um título, uma linha de tabela, um
    item novo de lista e uma mudança de citação encerram um bloco.
    """
    block: list[tuple[int, str]] = []
    for number, line in prose_lines(text):
        if block and not _continues(block[-1], number, line):
            yield block
            block = []
        if line.strip():
            block.append((number, line))
    if block:
        yield block


def _continues(last: tuple[int, str], number: int, line: str) -> bool:
    """Diz se uma linha continua o bloco da anterior."""
    previous, text = last
    if number != previous + 1 or not line.strip() or _ALONE.match(text):
        return False
    if text.lstrip().startswith(">"):
        return line.lstrip().startswith(">")
    return not (_BLOCK_START.match(line) or _BOLD_LABEL.match(line))


def _units(text: str) -> Iterator[tuple[int, str]]:
    """Divide um bloco nas células ou frases que a regra conta.

    Parameters
    ----------
    text : str
        O texto limpo do bloco.

    Yields
    ------
    tuple of int and str
        Onde a unidade começa no texto, e a unidade.
    """
    if text.lstrip().startswith("|"):
        for cell in text.strip().strip("|").split("|"):
            yield 0, _BOLD_LABEL.sub("", cell, count=1)
        return
    start = 0
    for end in _SENTENCE_END.finditer(text):
        yield start, text[start : end.start()]
        start = end.end()
    yield start, text[start:]


def _colon_lines(block: list[tuple[int, str]]) -> Iterator[int]:
    """Devolve a linha de cada segundo dois-pontos de uma unidade."""
    first_number, first_line = block[0]
    lines = [_BOLD_LABEL.sub("", first_line, count=1)]
    lines += [line for _number, line in block[1:]]
    text = _plain("\n".join(lines))
    for start, unit in _units(text):
        if unit.count(":") > 1:
            second = unit.index(":", unit.index(":") + 1)
            yield first_number + text.count("\n", 0, start + second)


def check_colons(text: str) -> list[Problem]:
    """Acha as frases e células com mais de um dois-pontos.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema para cada linha em que uma frase dessas recebe o
        segundo dois-pontos.
    """
    found = {
        number
        for block in _blocks(text)
        if not _TABLE_RULE.match(block[0][1])
        for number in _colon_lines(block)
    }
    return [
        Problem(number, "one-colon-per-sentence", "more than one colon")
        for number in sorted(found)
    ]


def check_sections(text: str) -> list[Problem]:
    """Acha as seções que não estão numeradas em sequência.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema para cada título `##` ou `###` fora de ordem.
    """
    problems: list[Problem] = []
    state = [0, 0]
    for number, line in prose_lines(text):
        match = _HEADING.match(line)
        found = _heading_problem(number, match, state) if match else None
        if found:
            problems.append(found)
    return problems


def _heading_problem(
    number: int, match: re.Match[str], state: list[int]
) -> Problem | None:
    """Confere o número de um título e avança os contadores.

    Parameters
    ----------
    number : int
        A linha do título.
    match : re.Match of str
        O título, dividido em marcas e texto.
    state : list of int
        A seção e a subseção atuais, atualizadas no lugar.

    Returns
    -------
    Problem or None
        O problema, ou None quando o título está certo.
    """
    mark = _NUMBER.match(f"{match['text']} ")
    top = len(match["hashes"]) == _TOP_LEVEL
    if top:
        state[:] = [state[0] + 1, 0]
    else:
        state[1] += 1
    if mark is None:
        return Problem(number, "numbered-sections", "heading not numbered")
    if not state[0]:
        return Problem(
            number, "numbered-sections", "subsection before any section"
        )
    expected = f"{state[0]}." if top else f"{state[0]}.{state[1]}."
    given = f"{mark['top']}." + (f"{mark['sub']}." if mark["sub"] else "")
    if given == expected:
        return None
    return _out_of_order(number, expected)


def _out_of_order(number: int, expected: str) -> Problem:
    """Monta o problema de um título com o número errado.

    Parameters
    ----------
    number : int
        A linha do título.
    expected : str
        O número com que o título deveria começar.

    Returns
    -------
    Problem
        O problema.
    """
    return Problem(
        number, "numbered-sections", f"heading should start with {expected}"
    )


def check_title(text: str) -> list[Problem]:
    """Acha um documento com o título `#` fora da primeira linha.

    Um título escrito em HTML na primeira linha conta, e um documento
    sem título e sem seção fica como está.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema para cada `#` fora do lugar, ou um para um documento
        que tem seções e não tem título.
    """
    lines = text.splitlines()
    html = bool(lines) and lines[0].lstrip().startswith("<h1")
    titles = [n for n, line in prose_lines(text) if _TITLE.match(line)]
    wrong = titles if html else [n for n in titles if n != 1]
    problems = [
        Problem(number, "numbered-sections", "one `#`, on the first line")
        for number in wrong
    ]
    sections = any(_HEADING.match(line) for _n, line in prose_lines(text))
    if sections and not titles and not html:
        problems.append(
            Problem(0, "numbered-sections", "no `#` title on the first line")
        )
    return problems


def check_selector(
    text: str, name: str, files: tuple[str, ...]
) -> list[Problem]:
    """Acha um README ou CONTRIBUTING sem o seletor de língua.

    Parameters
    ----------
    text : str
        O documento.
    name : str
        O nome do arquivo, como `README.en.md`.
    files : tuple of str
        Os nomes que precisam do seletor, como `README`.

    Returns
    -------
    list of Problem
        Um problema quando o seletor falta no topo.
    """
    if name.split(".", maxsplit=1)[0] not in files:
        return []
    top = "\n".join(text.splitlines()[:_TOP_LINES])
    if _SELECTOR in top and _PORTUGUESE in top and _ENGLISH in top:
        return []
    return [Problem(1, "language-selector", "language selector missing")]


def check_footer(text: str) -> list[Problem]:
    """Acha um documento que não termina com a linha de copyright.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema quando a última linha não tem o copyright e um link
        para a licença.
    """
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    last = lines[-1] if lines else ""
    if last.startswith("Copyright") and _LICENSE_LINK.search(last):
        return []
    return [Problem(len(lines), "footer", "copyright footer missing")]


def fence_openings(text: str) -> Iterator[tuple[int, str]]:
    """Percorre as cercas de abertura dos blocos de código.

    Parameters
    ----------
    text : str
        O documento.

    Yields
    ------
    tuple of int and str
        A linha da cerca e o que vem depois das marcas, a linguagem.
    """
    for number, _line, info in _walk(text):
        if info is not None:
            yield number, info


def check_fences(text: str) -> list[Problem]:
    """Acha os blocos de código que abrem sem linguagem.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    list of Problem
        Um problema para cada cerca de abertura sem linguagem.
    """
    return [
        Problem(number, "code-fence-language", "fence has no language")
        for number, info in fence_openings(text)
        if not info
    ]


def shape(text: str) -> tuple[int, int, int]:
    """Conta o que um par espelhado precisa ter em comum.

    Parameters
    ----------
    text : str
        O documento.

    Returns
    -------
    tuple of int, int and int
        O número de seções (`##` e `###`), de tabelas e de blocos de
        código.
    """
    sections = tables = 0
    inside_table = False
    for _number, line in prose_lines(text):
        if _HEADING.match(line):
            sections += 1
        is_row = line.lstrip().startswith("|")
        if is_row and not inside_table:
            tables += 1
        inside_table = is_row
    return sections, tables, sum(1 for _ in fence_openings(text))
