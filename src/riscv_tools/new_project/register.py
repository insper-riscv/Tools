"""List the components of a new platform in `paths.yaml`."""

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
    """A component to list.

    Parameters
    ----------
    name : str
        Name of the component.
    requires : tuple of str
        The components it needs.
    sources : tuple of str
        Its files, from the workspace root.
    """

    name: str
    requires: tuple[str, ...]
    sources: tuple[str, ...] = ()


def _block(component: NewComponent) -> str:
    """Write one component of `provides`."""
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
    """Write an empty `paths.yaml` of a workspace.

    Parameters
    ----------
    repository : str
        Name the manifests use for the workspace itself.

    Returns
    -------
    str
        The file.
    """
    return f"{_HEADER}repository: {repository}\nprovides:\n"


def register_paths(text: str, components: tuple[NewComponent, ...]) -> str:
    """Add components to the text of a `paths.yaml`.

    Parameters
    ----------
    text : str
        The text of the file.
    components : tuple of NewComponent
        What to add, at the end of `provides`.

    Returns
    -------
    str
        The new text.

    Raises
    ------
    ValueError
        If the file has no `provides` section.
    FileExistsError
        If a component of the same name is already listed.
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
    """Write new `requires` for a component of `paths.yaml`.

    Parameters
    ----------
    text : str
        The text of the file.
    name : str
        The component.
    requires : tuple of str
        What it needs.

    Returns
    -------
    str or None
        The new text; None when the file lists no such component with
        `requires` in one line.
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
