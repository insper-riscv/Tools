"""Read the rules of the Markdown guide from `markdown.yaml`."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

_Json = dict[str, Any]

RULE_NAMES = (
    "no-em-dash",
    "one-colon-per-sentence",
    "numbered-sections",
    "language-selector",
    "footer",
    "code-fence-language",
    "mirrored-pairs",
)


@dataclass(frozen=True)
class Pairs:
    """The files that exist in two languages.

    Attributes
    ----------
    files : tuple of str
        The names without extension, such as `README`.
    suffix : str
        The ending of the English version, such as `.en.md`.
    """

    files: tuple[str, ...] = ()
    suffix: str = ".en.md"


@dataclass(frozen=True)
class Rules:
    """Which rules apply and which files are left out.

    Attributes
    ----------
    enabled : frozenset of str
        The names of the rules that are on.
    pairs : Pairs
        The settings of the `mirrored-pairs` rule.
    exclude : tuple of str
        The globs of the files the rules skip.
    """

    enabled: frozenset[str] = field(default_factory=frozenset[str])
    pairs: Pairs = field(default_factory=Pairs)
    exclude: tuple[str, ...] = ()


def load_rules(path: Path) -> Rules:
    """Read the rules from a `markdown.yaml`.

    Parameters
    ----------
    path : Path
        The file.

    Returns
    -------
    Rules
        The rules; an unknown rule name is an error.

    Raises
    ------
    ValueError
        The file names a rule that does not exist or is not a mapping.
    """
    data = yaml.safe_load(path.read_text())
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a mapping")
    document = cast("_Json", data)
    section = cast("_Json", document.get("rules") or {})
    unknown = sorted(set(section) - set(RULE_NAMES))
    if unknown:
        raise ValueError(f"{path} names unknown rules: {', '.join(unknown)}")
    enabled = frozenset(name for name, on in section.items() if on)
    given = section.get("mirrored-pairs")
    pairs = Pairs()
    if isinstance(given, dict):
        values = cast("_Json", given)
        pairs = Pairs(
            tuple(str(name) for name in values.get("files", [])),
            str(values.get("suffix", ".en.md")),
        )
    listed = cast("list[object]", document.get("exclude") or [])
    exclude = tuple(str(glob) for glob in listed)
    return Rules(enabled, pairs, exclude)
