"""Confere se nomes de placa, família ou fabricante não vazam da pasta.

A parte portável de um repositório (o SoC, os núcleos, as memórias) fala
com os vizinhos por contratos de interface e não nomeia uma placa, uma
família de FPGA nem uma primitiva de fabricante. Esses nomes ficam nas
pastas de fabricante (`altera/`) e nos dados de placa (`boards/`). A
regra `purity` do `check-tree` lê os arquivos da caminhada (veja
`repo_walk`) fora dessas pastas e relata cada termo que achar.

Os termos são dados. O `purity.yaml`, ao lado deste módulo, traz os
padrões; a subseção `purity` da seção `tree` do `paths.yaml` do
repositório acrescenta a eles:

```yaml
tree:
  purity:
    vendor_folders: [cyclone-v]   # somado às pastas padrão
    terms:
      boards: [my-board]          # somado ao grupo de mesmo nome
    exceptions:
      src/legacy/top.vhd: wrapper mantido até o pacote da placa existir
```

Uma exceção é um caminho, uma pasta ou um padrão (`fnmatch`) com a
justificativa. Uma exceção sem justificativa, ou que não dispense nada,
é um problema.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.repo_walk import list_files

_DEFAULTS = Path(__file__).with_name("purity.yaml")
_LEFT = r"(?<![0-9A-Za-z])"
_NOT_A_LETTER = r"(?![^\W\d_])"
_SEPARATOR = "[-_ ]?"


@dataclass
class _Term:
    """Um termo proibido, compilado.

    Parameters
    ----------
    group : str
        O grupo do termo, como `boards`.
    text : str
        O termo como escrito nos dados; um `*` no fim tira a fronteira
        da direita.
    """

    group: str
    text: str
    pattern: re.Pattern[str] = field(init=False)

    def __post_init__(self) -> None:
        """Compila o padrão do termo."""
        text = self.text
        body = text.removesuffix("*")
        parts = [
            _SEPARATOR if char in "- " else re.escape(char) for char in body
        ]
        right = "" if text.endswith("*") else _NOT_A_LETTER
        self.pattern = re.compile(
            f"{_LEFT}{''.join(parts)}{right}", re.IGNORECASE
        )


def _mapping(value: Any) -> dict[str, Any]:
    """Lê um valor YAML que precisa ser um mapa.

    Parameters
    ----------
    value : Any
        O valor lido.

    Returns
    -------
    dict of str to Any
        O mapa; vazio quando o valor não é um.
    """
    if not isinstance(value, dict):
        return {}
    return {
        str(key): item for key, item in cast("dict[Any, Any]", value).items()
    }


def _strings(value: Any) -> list[str]:
    """Lê um valor YAML que precisa ser uma lista de strings.

    Parameters
    ----------
    value : Any
        O valor lido.

    Returns
    -------
    list of str
        Os itens como strings; vazio quando o valor não é uma lista.
    """
    if not isinstance(value, list):
        return []
    return [str(item) for item in cast("list[Any]", value)]


def _load_defaults() -> dict[str, Any]:
    """Lê os dados padrão da regra.

    Returns
    -------
    dict of str to Any
        O conteúdo do `purity.yaml`.
    """
    return _mapping(yaml.safe_load(_DEFAULTS.read_text(encoding="utf-8")))


def _terms(default: dict[str, Any], extra: dict[str, Any]) -> list[_Term]:
    """Junta os termos padrão com os do repositório.

    Parameters
    ----------
    default : dict of str to Any
        Os dados do `purity.yaml`.
    extra : dict of str to Any
        A subseção `purity` do repositório.

    Returns
    -------
    list of _Term
        Os termos, cada grupo na ordem em que foi escrito.
    """
    groups = _mapping(default.get("terms"))
    for group, items in _mapping(extra.get("terms")).items():
        groups[group] = [*_strings(groups.get(group)), *_strings(items)]
    return [
        _Term(group, text)
        for group, items in groups.items()
        for text in _strings(items)
    ]


def _outside(
    root: Path, suffixes: tuple[str, ...], folders: frozenset[str]
) -> Iterator[Path]:
    """Lista os arquivos que a regra lê.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    suffixes : tuple of str
        As extensões a ler.
    folders : frozenset of str
        As pastas de fabricante, pelo nome em minúsculas.

    Yields
    ------
    Path
        Cada arquivo com uma das extensões que não tem pasta de
        fabricante no caminho.
    """
    seen: set[Path] = set()
    for suffix in suffixes:
        for path in list_files(root, suffix):
            parents = {part.lower() for part in path.relative_to(root).parts}
            if path not in seen and not parents & folders:
                seen.add(path)
                yield path


def _hits(text: str, terms: list[_Term]) -> dict[str, tuple[int, int]]:
    """Acha os termos proibidos num texto.

    Parameters
    ----------
    text : str
        O conteúdo de um arquivo.
    terms : list of _Term
        Os termos a procurar.

    Returns
    -------
    dict of str to tuple of int and int
        Para cada termo como `<grupo>:<termo>`, a primeira linha em que
        aparece e quantas vezes aparece.
    """
    found: dict[str, tuple[int, int]] = {}
    for term in terms:
        matches = list(term.pattern.finditer(text))
        if matches:
            first = text.count("\n", 0, matches[0].start()) + 1
            found[f"{term.group}:{term.text}"] = (first, len(matches))
    return found


def _excused(relative: str, exceptions: dict[str, str]) -> list[str]:
    """Acha as exceções que cobrem um arquivo.

    Parameters
    ----------
    relative : str
        O caminho do arquivo, relativo à raiz.
    exceptions : dict of str to str
        As exceções, por caminho, pasta ou padrão.

    Returns
    -------
    list of str
        As chaves das exceções que casam com o arquivo.
    """
    return [
        key
        for key in exceptions
        if fnmatchcase(relative, key)
        or relative.startswith(key.rstrip("/") + "/")
    ]


def _scope(
    default: dict[str, Any], extra: dict[str, Any]
) -> tuple[frozenset[str], tuple[str, ...]]:
    """Junta pastas de fabricante e extensões dos padrões e extras."""
    folders = frozenset(
        name.lower()
        for name in (
            *_strings(default.get("vendor_folders")),
            *_strings(extra.get("vendor_folders")),
        )
    )
    suffixes = tuple(
        dict.fromkeys(
            (
                *_strings(default.get("suffixes")),
                *_strings(extra.get("suffixes")),
            )
        )
    )
    return folders, suffixes


def _exceptions(
    default: dict[str, Any], extra: dict[str, Any]
) -> dict[str, str]:
    """Junta arquivos dispensados dos padrões e extras, com motivos."""
    return {
        str(key): str(why or "").strip()
        for key, why in {
            **_mapping(default.get("exceptions")),
            **_mapping(extra.get("exceptions")),
        }.items()
    }


def rule_purity(root: Path, _kind: str, config: dict[str, Any]) -> list[str]:
    """Relata nomes de placa e fabricante fora das pastas certas.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    config : dict of str to Any
        A seção `tree`, com a subseção `purity` opcional.

    Returns
    -------
    list of str
        Um problema para cada termo em cada arquivo, com a primeira
        linha e a contagem; um para cada exceção sem justificativa e um
        para cada exceção que não dispensa arquivo nenhum.
    """
    default = _load_defaults()
    extra = _mapping(config.get("purity"))
    terms = _terms(default, extra)
    folders, suffixes = _scope(default, extra)
    exceptions = _exceptions(default, extra)
    problems = [
        f"exception {key} has no justification"
        for key, why in sorted(exceptions.items())
        if not why
    ]
    used: set[str] = set()
    for path in sorted(_outside(root, suffixes, folders)):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8", errors="replace")
        hits = _hits(text, terms)
        if not hits:
            continue
        covering = _excused(relative, exceptions)
        used.update(covering)
        if covering:
            continue
        problems.extend(
            f"{relative}:{line}: {name} ({count}x) outside the vendor folders"
            for name, (line, count) in sorted(
                hits.items(), key=lambda item: item[1][0]
            )
        )
    problems.extend(
        f"exception {key} excuses no file"
        for key in sorted(set(exceptions) - used)
    )
    return problems
