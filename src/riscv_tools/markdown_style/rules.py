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


def _walk(text: str) -> Iterator[tuple[int, str, str | None]]:
    """Walk the lines and tell prose, opening fences and code apart.

    A block closes with a fence of the same character, at least as long
    as the one that opened it and with no language (CommonMark).

    Yields
    ------
    tuple of int, str and str or None
        The line number, the line and what it is: None for prose, the
        language for an opening fence; code lines are not given.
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
    for number, line, info in _walk(text):
        if info is None:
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


def _plain(text: str) -> str:
    """Strip from a text what the colon rule does not count.

    Parameters
    ----------
    text : str
        A block of prose or a row of a table.

    Returns
    -------
    str
        The text without inline code, link targets, URLs and times,
        with the same number of lines.
    """
    text = _CODE_SPAN.sub(lambda m: "\n" * m.group().count("\n"), text)
    text = _LINK_TARGET.sub("]", text)
    text = _URL.sub("", text)
    return _TIME.sub("0", text)


def _blocks(text: str) -> Iterator[list[tuple[int, str]]]:
    """Group the lines of prose that are one paragraph or list item.

    A blank line, a fence, a heading, a table row, a new list item and a
    change of quote end a block.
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
    """Tell whether a line goes on with the block of the last one."""
    previous, text = last
    if number != previous + 1 or not line.strip() or _ALONE.match(text):
        return False
    if text.lstrip().startswith(">"):
        return line.lstrip().startswith(">")
    return not (_BLOCK_START.match(line) or _BOLD_LABEL.match(line))


def _units(text: str) -> Iterator[tuple[int, str]]:
    """Split a block into the cells or sentences the colon rule counts.

    Parameters
    ----------
    text : str
        The plain text of the block.

    Yields
    ------
    tuple of int and str
        Where the unit starts in the text, and the unit.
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
    """Give the line of each second colon of a unit of the block."""
    first_number, first_line = block[0]
    lines = [_BOLD_LABEL.sub("", first_line, count=1)]
    lines += [line for _number, line in block[1:]]
    text = _plain("\n".join(lines))
    for start, unit in _units(text):
        if unit.count(":") > 1:
            second = unit.index(":", unit.index(":") + 1)
            yield first_number + text.count("\n", 0, start + second)


def check_colons(text: str) -> list[Problem]:
    """Find the sentences and cells with more than one colon.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each line where such a sentence gets its second
        colon.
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


def check_title(text: str) -> list[Problem]:
    """Find a document whose only `#` title is not on the first line.

    A title written in HTML on the first line counts, and a document
    with no title and no section is left alone.

    Parameters
    ----------
    text : str
        The document.

    Returns
    -------
    list of Problem
        One problem for each `#` out of place, or one for a document
        that has sections and no title.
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
    if last.startswith("Copyright") and _LICENSE_LINK.search(last):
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
    for number, _line, info in _walk(text):
        if info is not None:
            yield number, info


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
