"""Edita blocos de um arquivo à mão sem mudar o que já está certo.

Um bloco só é reescrito quando o conteúdo difere, e a comparação
ignora o alinhamento com espaços, então um arquivo em dia fica byte a
byte igual.
"""

import re
from collections.abc import Callable, Sequence


def _normal(lines: Sequence[str]) -> list[str]:
    """Compara linhas sem o alinhamento e sem as linhas vazias."""
    return [
        line[: len(line) - len(line.lstrip())] + " ".join(line.split())
        for line in lines
        if line.strip()
    ]


def merged(
    current: Sequence[str],
    wanted: Sequence[str],
    managed: Callable[[str], bool],
) -> list[str]:
    """Junta o que existe com o que a tabela pede, sem reordenar.

    Parameters
    ----------
    current : sequence of str
        Os itens de hoje.
    wanted : sequence of str
        Os itens gerenciados que devem existir.
    managed : callable
        Diz se um item pertence à tabela; os outros ficam como estão.

    Returns
    -------
    list of str
        Os itens de hoje sem os gerenciados que sobraram, seguidos dos
        que faltavam.
    """
    stripped = {" ".join(w.split()) for w in wanted}
    kept = [
        item
        for item in current
        if not managed(item) or " ".join(item.split()) in stripped
    ]
    have = {" ".join(item.split()) for item in kept}
    return kept + [w for w in wanted if " ".join(w.split()) not in have]


def replace_lines(
    text: str,
    anchor: str,
    item: str,
    update: Callable[[list[str]], list[str]],
) -> str:
    """Reescreve as linhas seguidas que casam com `item` após `anchor`.

    Parameters
    ----------
    text : str
        O arquivo.
    anchor : str
        Expressão regular da linha que precede o bloco.
    item : str
        Expressão regular de cada linha do bloco.
    update : callable
        Recebe as linhas do bloco e devolve as novas.

    Returns
    -------
    str
        O arquivo, inalterado quando o bloco já diz o mesmo.

    Raises
    ------
    ValueError
        Quando o arquivo não tem a âncora ou o bloco.
    """
    lines = text.split("\n")
    at = next(
        (i for i, line in enumerate(lines) if re.search(anchor, line)), None
    )
    if at is None:
        raise ValueError(f"no line matches {anchor!r}")
    start = next(
        (i for i in range(at, len(lines)) if re.match(item, lines[i])), None
    )
    if start is None:
        raise ValueError(f"no block {item!r} after {anchor!r}")
    end = start
    while end < len(lines) and re.match(item, lines[end]):
        end += 1
    current = lines[start:end]
    new = update(current)
    if _normal(new) == _normal(current):
        return text
    return "\n".join([*lines[:start], *new, *lines[end:]])


def replace_region(text: str, name: str, body: str) -> str:
    """Reescreve o que está entre os marcadores de um trecho gerado.

    Parameters
    ----------
    text : str
        O arquivo.
    name : str
        O nome do trecho, o dos marcadores `extensions:begin` e
        `extensions:end`.
    body : str
        O conteúdo gerado.

    Returns
    -------
    str
        O arquivo, inalterado quando o trecho já diz o mesmo.

    Raises
    ------
    ValueError
        Quando o arquivo não tem os dois marcadores.
    """
    pattern = re.compile(
        rf"^([^\n]*extensions:begin {name}\n)(.*?)"
        rf"(^[^\n]*extensions:end {name}$)",
        re.MULTILINE | re.DOTALL,
    )
    found = pattern.search(text)
    if found is None:
        raise ValueError(f"no generated region {name!r}")
    if _normal(found.group(2).split("\n")) == _normal(body.split("\n")):
        return text
    head, tail = text[: found.start(2)], text[found.end(2) :]
    return f"{head}{body}\n{tail}"


def replace_flow_list(
    line: str, update: Callable[[list[str]], list[str]]
) -> str:
    """Reescreve a lista `[a, b]` de uma linha de YAML.

    Parameters
    ----------
    line : str
        A linha.
    update : callable
        Recebe os itens e devolve os novos.

    Returns
    -------
    str
        A linha, inalterada quando os itens não mudam.

    Raises
    ------
    ValueError
        Quando a linha não tem uma lista.
    """
    found = re.search(r"\[(.*)\]", line)
    if found is None:
        raise ValueError(f"no list in {line!r}")
    current = [i.strip() for i in found.group(1).split(",") if i.strip()]
    new = update(current)
    if new == current:
        return line
    return f"{line[: found.start()]}[{', '.join(new)}]{line[found.end() :]}"
