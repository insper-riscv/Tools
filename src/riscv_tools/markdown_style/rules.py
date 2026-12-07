"""The rules of the Markdown guide that a program can check."""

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
_BOLD_LABEL = re.compile(r"^\s*(?:[-*]\s+)?\*\*[^*\n]+(?::\*\*|\*\*:)")
_TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{3,}")
_SENTENCE_END = re.compile(r"[.!?;]\s+")
_SELECTOR = "\U0001f310 ["
_PORTUGUESE = "[Portugu"
_ENGLISH = "[English]"
_TOP_LINES = 6
_TOP_LEVEL = 2


class Problem(NamedTuple):
    """A rule a line of a file breaks.

    Attributes
    ----------
    line : int
        The line, counted from 1; 0 for the file as a whole.
    rule : str
        The name of the rule.
    message : str
        What is wrong.
    """

    line: int
    rule: str
    message: str


def prose_lines(text: str) -> Iterator[tuple[int, str]]:
    """Walk the lines of a document that are outside fenced code.

    Parameters
    ----------
    text : str
        The document.

    Yields
    ------
    tuple of int and str
        The line number, from 1, and the line.
    """
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        match = _FENCE.match(line.strip())
        if fence:
            if match and match["mark"][0] == fence[0] and not match["info"]:
                fence = ""
        elif match:
            fence = match["mark"]
        else:
            yield number, line


def check_em_dash(text: str) -> list[Problem]:
    """Find the em dashes outside code.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each line with the character.
    """
    return [
        Problem(number, "no-em-dash", "em dash outside code")
        for number, line in prose_lines(text)
        if EM_DASH in _INLINE_CODE.sub("", line)
    ]


def _plain(line: str) -> str:
    """Strip from a line what the colon rule does not count.

    Parameters
    ----------
    line : str
        A line of prose or a row of a table.

    Returns
    -------
    str
        The line without inline code, link targets, URLs, times and the
        bold label that opens a paragraph.
    """
    line = _BOLD_LABEL.sub("", line, count=1)
    line = _INLINE_CODE.sub("", line)
    line = _LINK_TARGET.sub("]", line)
    line = _URL.sub("", line)
    return _TIME.sub("0", line)


def _sentences(line: str) -> list[str]:
    """Split a line into the units the colon rule counts.

    Parameters
    ----------
    line : str
        A line of prose or a row of a table.

    Returns
    -------
    list of str
        The cells of a table row, or the sentences of a line.
    """
    plain = _plain(line)
    if plain.lstrip().startswith("|"):
        return plain.strip().strip("|").split("|")
    return _SENTENCE_END.split(plain)


def check_colons(text: str) -> list[Problem]:
    """Find the sentences and cells with more than one colon.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each line that has such a sentence.
    """
    return [
        Problem(number, "one-colon-per-sentence", "more than one colon")
        for number, line in prose_lines(text)
        if not _TABLE_RULE.match(line)
        and any(unit.count(":") > 1 for unit in _sentences(line))
    ]


def check_sections(text: str) -> list[Problem]:
    """Find the sections that are not numbered in sequence.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each `##` or `###` heading out of order.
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
    """Check the number of one heading and advance the counters.

    Parameters
    ----------
    number : int
        The line of the heading.
    match : re.Match of str
        The heading, split into its marks and text.
    state : list of int
        The current section and subsection; updated in place.

    Returns
    -------
    Problem or None
        The problem, or None when the heading is right.
    """
    mark = _NUMBER.match(f"{match['text']} ")
    top = len(match["hashes"]) == _TOP_LEVEL
    if top:
        state[:] = [state[0] + 1, 0]
    else:
        state[1] += 1
    if mark is None:
        return Problem(number, "numbered-sections", "heading not numbered")
    expected = f"{state[0]}." if top else f"{state[0]}.{state[1]}."
    given = f"{mark['top']}." + (f"{mark['sub']}." if mark["sub"] else "")
    if given == expected:
        return None
    return _out_of_order(number, expected)


def _out_of_order(number: int, expected: str) -> Problem:
    """Build the problem of a heading with the wrong number.

    Parameters
    ----------
    number : int
        The line of the heading.
    expected : str
        The number the heading should start with.

    Returns
    -------
    Problem
        The problem.
    """
    return Problem(
        number, "numbered-sections", f"heading should start with {expected}"
    )


def check_selector(
    text: str, name: str, files: tuple[str, ...]
) -> list[Problem]:
    """Find a README or CONTRIBUTING without the language selector.

    Parameters
    ----------
    text : str
        The document.
    name : str
        The file name, such as `README.en.md`.
    files : tuple of str
        The names that need the selector, such as `README`.

    Returns
    -------
    list of Problem
        One problem when the selector is missing from the top.
    """
    if name.split(".", maxsplit=1)[0] not in files:
        return []
    top = "\n".join(text.splitlines()[:_TOP_LINES])
    if _SELECTOR in top and _PORTUGUESE in top and _ENGLISH in top:
        return []
    return [Problem(1, "language-selector", "language selector missing")]


def check_footer(text: str) -> list[Problem]:
    """Find a document that does not end with the copyright line.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem when the last line has no copyright and no link to
        the license.
    """
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    last = lines[-1] if lines else ""
    if last.startswith("Copyright") and "LICENSE" in last:
        return []
    return [Problem(len(lines), "footer", "copyright footer missing")]


def fence_openings(text: str) -> Iterator[tuple[int, str]]:
    """Walk the opening fences of the code blocks of a document.

    Parameters
    ----------
    text : str
        The document.

    Yields
    ------
    tuple of int and str
        The line of the fence and what follows the marks, the language.
    """
    fence = ""
    for number, line in enumerate(text.splitlines(), start=1):
        match = _FENCE.match(line.strip())
        if fence:
            if match and match["mark"][0] == fence[0] and not match["info"]:
                fence = ""
        elif match:
            fence = match["mark"]
            yield number, match["info"].strip()


def check_fences(text: str) -> list[Problem]:
    """Find the code blocks that open without a language.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each opening fence with no language.
    """
    return [
        Problem(number, "code-fence-language", "fence has no language")
        for number, info in fence_openings(text)
        if not info
    ]


def shape(text: str) -> tuple[int, int, int]:
    """Count what a mirrored pair must have in common.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    tuple of int, int and int
        The number of sections (`##` and `###`), of tables and of code
        blocks.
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
