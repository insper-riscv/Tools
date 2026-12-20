"""Lê as regras do guia de Markdown do `markdown.yaml`."""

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
    """Os arquivos que existem em duas línguas.

    Attributes
    ----------
    files : tuple of str
        Os nomes sem extensão, como `README`.
    suffix : str
        A terminação da versão em inglês, como `.en.md`.
    """

    files: tuple[str, ...] = ()
    suffix: str = ".en.md"


@dataclass(frozen=True)
class Rules:
    """Quais regras valem e quais arquivos ficam de fora.

    Attributes
    ----------
    enabled : frozenset of str
        Os nomes das regras ligadas.
    pairs : Pairs
        As opções da regra `mirrored-pairs`.
    exclude : tuple of str
        Os globs dos arquivos que as regras ignoram.
    """

    enabled: frozenset[str] = field(default_factory=frozenset[str])
    pairs: Pairs = field(default_factory=Pairs)
    exclude: tuple[str, ...] = ()


def load_rules(path: Path) -> Rules:
    """Lê as regras de um `markdown.yaml`.

    Parameters
    ----------
    path : Path
        O arquivo.

    Returns
    -------
    Rules
        As regras. Um nome de regra desconhecido é erro.

    Raises
    ------
    ValueError
        O arquivo nomeia uma regra que não existe ou não é um mapa.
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
