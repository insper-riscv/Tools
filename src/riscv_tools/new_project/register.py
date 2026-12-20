"""Registra os componentes de uma plataforma nova no `paths.yaml`."""

import re
from dataclasses import dataclass

PATHS_FILE = "paths.yaml"
_HEADER = (
    "# Componentes das plataformas deste projeto, escritos por\n"
    "# `riscv-tools new-project`. A lista de fontes de uma plataforma é o\n"
    "# fecho do componente `top` dela (`riscv-tools sources`).\n"
)
_PROVIDES = re.compile(r"^provides:[ \t]*(\{\})?[ \t]*\n", re.MULTILINE)
_TOP_LEVEL = re.compile(r"^[^\s#]", re.MULTILINE)


@dataclass(frozen=True)
class NewComponent:
    """Um componente a registrar.

    Parameters
    ----------
    name : str
        Nome do componente.
    requires : tuple of str
        Os componentes de que ele precisa.
    sources : tuple of str
        Seus arquivos, a partir da raiz do espaço de trabalho.
    """

    name: str
    requires: tuple[str, ...]
    sources: tuple[str, ...] = ()


def _block(component: NewComponent) -> str:
    """Escreve um componente de `provides`."""
    sources = (
        "    sources: []\n"
        if not component.sources
        else "    sources:\n"
        + "".join(f"      - {path}\n" for path in component.sources)
    )
    return (
        f"  {component.name}:\n"
        f"    requires: [{', '.join(component.requires)}]\n{sources}"
    )


def new_paths(repository: str) -> str:
    """Escreve o `paths.yaml` vazio de um espaço de trabalho.

    Parameters
    ----------
    repository : str
        Nome que os manifestos usam para o próprio espaço de trabalho.

    Returns
    -------
    str
        O arquivo.
    """
    return f"{_HEADER}repository: {repository}\nprovides:\n"


def register_paths(text: str, components: tuple[NewComponent, ...]) -> str:
    """Acrescenta componentes ao texto de um `paths.yaml`.

    Parameters
    ----------
    text : str
        O texto do arquivo.
    components : tuple of NewComponent
        O que acrescentar, no fim de `provides`.

    Returns
    -------
    str
        O novo texto.

    Raises
    ------
    ValueError
        Se o arquivo não tiver a seção `provides`.
    FileExistsError
        Se um componente de mesmo nome já estiver registrado.
    """
    found = _PROVIDES.search(text)
    if found is None:
        raise ValueError(f"{PATHS_FILE} has no `provides` section")
    for component in components:
        if re.search(rf"^  {component.name}:", text, re.MULTILINE):
            raise FileExistsError(
                f"{PATHS_FILE} already has the component {component.name}"
            )
    after = _TOP_LEVEL.search(text, found.end())
    end = len(text) if after is None else after.start()
    section = text[found.end() : end]
    if section and not section.endswith("\n"):
        section += "\n"
    added = "".join(_block(component) for component in components)
    return text[: found.start()] + "provides:\n" + section + added + text[end:]


def replace_requires(
    text: str, name: str, requires: tuple[str, ...]
) -> str | None:
    """Escreve um novo `requires` para um componente do `paths.yaml`.

    Parameters
    ----------
    text : str
        O texto do arquivo.
    name : str
        O componente.
    requires : tuple of str
        Do que ele precisa.

    Returns
    -------
    str or None
        O novo texto; None quando o arquivo não lista esse componente
        com `requires` numa única linha.
    """
    pattern = rf"^(  {re.escape(name)}:\n    requires: )\[[^\]\n]*\]"
    new, count = re.subn(
        pattern,
        lambda found: f"{found[1]}[{', '.join(requires)}]",
        text,
        count=1,
        flags=re.MULTILINE,
    )
    return new if count else None
