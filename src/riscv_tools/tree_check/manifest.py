"""Lê e confere o manifesto `provides` de um repositório.

O `paths.yaml` de um repositório VHDL pode declarar que arquivos formam
cada componente e de que componentes ele precisa:

```yaml
repository: Memory   # opcional; por padrão, o nome da pasta
provides:
  onchip_ram:
    requires: [Common-Components/utils, ram_simulation]
    sources: [src/data memory/SoC/onchip_ram_port.vhd]
    needs: [block_ram]   # opcional: recursos de placa de que depende
```

As `sources` seguem a ordem em que o GHDL as analisa. Um nome em
`requires` sem prefixo é um componente do mesmo repositório;
`<repositório>/<componente>` nomeia um de outro. A regra `manifest` do
`check-tree` só roda em repositórios que declaram `provides`; o
`riscv-tools sources` lê os manifestos para emitir a lista de arquivos
de um alvo. A regra também confere o formato das seções `ipxact` e
`interfaces` (veja `riscv_tools.ipxact.manifest`). A regra
`provides-required` reprova um repositório de tipo VHDL que não declare
nenhum, a menos que a seção `tree` dele defina `require_provides:
false`; qualquer outro tipo pode pedir por ela com `require_provides:
true`.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.ipxact.manifest import manifest_problems
from riscv_tools.repo_walk import list_files

REQUIRED_KINDS = frozenset(
    {"common-components", "core", "memory", "peripherals", "top"}
)

# Os tipos de recurso de placa que `needs` de um componente aceita.
NEED_TYPES = frozenset(
    {
        "block_ram",
        "sdram",
        "sram",
        "nor",
        "onchip_flash",
        "serial_flash",
        "vjtag",
    }
)


@dataclass(frozen=True)
class Component:
    """Um grupo de arquivos fonte construído e reusado como unidade.

    Parameters
    ----------
    sources : tuple of str
        Os arquivos do componente, relativos à raiz do repositório e na
        ordem em que são analisados.
    requires : tuple of str
        Os componentes de que ele precisa, como escritos no manifesto.
    needs : tuple of str, optional
        Os tipos de recurso de placa de que ele depende (`NEED_TYPES`).
    """

    sources: tuple[str, ...]
    requires: tuple[str, ...]
    needs: tuple[str, ...] = ()


@dataclass(frozen=True)
class Provides:
    """O manifesto `provides` de um repositório.

    Parameters
    ----------
    repository : str
        O nome que outros manifestos usam para alcançar este
        repositório.
    components : dict of str to Component
        Os componentes, indexados pelo nome.
    """

    repository: str
    components: dict[str, Component]


def _strings(value: Any) -> list[str] | None:
    """Lê um valor YAML que precisa ser uma lista de strings.

    Parameters
    ----------
    value : Any
        O valor lido.

    Returns
    -------
    list of str or None
        As strings; None quando o valor não é uma lista de strings.
    """
    if value is None:
        return []
    if not isinstance(value, list):
        return None
    items = cast("list[Any]", value)
    if not all(isinstance(item, str) for item in items):
        return None
    return cast("list[str]", items)


def _component_problems(
    name: str,
    sources: list[str] | None,
    requires: list[str] | None,
    needs: list[str] | None,
) -> list[str]:
    """Lista o que está malformado nos campos de um componente."""
    problems: list[str] = []
    if sources is None or (not sources and not requires):
        problems.append(f"{name}: `sources` is a non-empty list of paths")
    if requires is None:
        problems.append(f"{name}: `requires` is a list of names")
    if needs is None:
        problems.append(f"{name}: `needs` is a list of resource types")
    else:
        problems.extend(
            f"{name}: `needs` {item} is not one of "
            f"{', '.join(sorted(NEED_TYPES))}"
            for item in needs
            if item not in NEED_TYPES
        )
    return problems


def _read_component(
    name: str, raw: Any, problems: list[str]
) -> Component | None:
    """Lê um componente, relatando o que está malformado.

    Parameters
    ----------
    name : str
        O nome do componente.
    raw : Any
        O valor lido do componente.
    problems : list of str
        Recebe uma linha para cada malformação.

    Returns
    -------
    Component or None
        O componente; None quando está malformado.
    """
    if not isinstance(raw, dict):
        problems.append(f"{name}: a component is a mapping")
        return None
    body = cast("dict[str, Any]", raw)
    sources = _strings(body.get("sources"))
    requires = _strings(body.get("requires"))
    needs = _strings(body.get("needs"))
    problems.extend(_component_problems(name, sources, requires, needs))
    if sources is None or requires is None or needs is None:
        return None
    return Component(tuple(sources), tuple(requires), tuple(needs))


def _raw(root: Path) -> tuple[Any, Any]:
    """Lê os valores crus `repository` e `provides` do `paths.yaml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    tuple of (Any, Any)
        Os valores lidos; None para cada um que falta.
    """
    manifest = root / "paths.yaml"
    if not manifest.is_file():
        return None, None
    data = yaml.safe_load(manifest.read_text())
    if not isinstance(data, dict):
        return None, None
    top = cast("dict[str, Any]", data)
    return top.get("repository"), top.get("provides")


def load_provides(
    root: Path, default_name: str | None = None
) -> tuple[Provides | None, list[str]]:
    """Lê a seção `provides` do `paths.yaml` do repositório.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    default_name : str, optional
        O nome do repositório quando o `paths.yaml` não tem
        `repository`; por padrão, o nome da pasta raiz.

    Returns
    -------
    tuple of (Provides or None, list of str)
        O manifesto, None quando o repositório não declara nenhum ou ele
        está malformado demais para uso, e uma linha para cada
        malformação.
    """
    repository, raw = _raw(root)
    if raw is None:
        return None, []
    if not isinstance(raw, dict) or not raw:
        return None, ["provides is a mapping of components"]
    problems: list[str] = []
    components: dict[str, Component] = {}
    for name, body in cast("dict[Any, Any]", raw).items():
        component = _read_component(str(name), body, problems)
        if component is not None:
            components[str(name)] = component
    if problems:
        return None, problems
    name = repository if isinstance(repository, str) else default_name
    return Provides(name or root.name, components), []


def _reaches_itself(
    components: dict[str, Component], start: str, prefix: str
) -> bool:
    """Diz se um componente requer a si mesmo, direta ou indiretamente.

    Parameters
    ----------
    components : dict of str to Component
        Os componentes do repositório.
    start : str
        O componente de onde seguir.
    prefix : str
        O prefixo de repositório tirado dos nomes das dependências.

    Returns
    -------
    bool
        True quando as dependências levam de volta a `start`.
    """
    stack = [dep.removeprefix(prefix) for dep in components[start].requires]
    seen: set[str] = set()
    while stack:
        name = stack.pop()
        if name == start:
            return True
        if name in seen or name not in components:
            continue
        seen.add(name)
        stack.extend(
            dep.removeprefix(prefix) for dep in components[name].requires
        )
    return False


def _cycle(components: dict[str, Component], own: str) -> list[str]:
    """Acha os ciclos de dependência entre os componentes.

    Parameters
    ----------
    components : dict of str to Component
        Os componentes do repositório.
    own : str
        O nome do repositório, para reconhecer os nomes prefixados dele.

    Returns
    -------
    list of str
        Um problema para cada componente que faz parte de um ciclo,
        direta ou indiretamente.
    """
    prefix = f"{own}/"
    return [
        f"{start}: is part of a requires cycle"
        for start in sorted(components)
        if _reaches_itself(components, start, prefix)
    ]


def _listed_again(path: str, first: str, name: str) -> str:
    """Diz quais componentes listam um arquivo pela segunda vez."""
    if first == name:
        return f"{path} is listed twice by {name}"
    return f"{path} is listed by {first} and by {name}"


def _file_problems(
    root: Path, provides: Provides
) -> tuple[list[str], set[str]]:
    """Confere os arquivos que os componentes listam.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    provides : Provides
        O manifesto.

    Returns
    -------
    tuple of (list of str, set of str)
        Os problemas (arquivos que faltam, arquivos em dois
        componentes) e o conjunto dos arquivos listados.
    """
    problems: list[str] = []
    owner: dict[str, str] = {}
    for name, component in provides.components.items():
        for path in component.sources:
            if not (root / path).is_file():
                problems.append(f"{name}: {path} does not exist")
            elif path in owner:
                problems.append(_listed_again(path, owner[path], name))
            owner.setdefault(path, name)
    return problems, set(owner)


def rule_manifest(
    root: Path, _kind: str, _config: dict[str, Any]
) -> list[str]:
    """Relata um manifesto `provides` que não bate com a árvore.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    _kind : str
        O tipo de repositório; não usado por esta regra.
    _config : dict of str to Any
        A seção `tree`; não usada por esta regra.

    Returns
    -------
    list of str
        Um problema para cada malformação, arquivo que falta, `.vhd` de
        `src/` ou `base/src/` não listado por nenhum componente,
        dependência desconhecida do próprio repositório e ciclo de
        dependência. Vazio quando o repositório não declara `provides`.
    """
    provides, problems = load_provides(root)
    problems.extend(manifest_problems(root))
    if provides is None:
        return problems
    file_problems, listed = _file_problems(root, provides)
    problems.extend(file_problems)
    problems.extend(
        f"{path.relative_to(root).as_posix()} is listed by no component"
        for folder in ("src", "base/src")
        for path in list_files(root, ".vhd", folder)
        if path.relative_to(root).as_posix() not in listed
    )
    prefix = f"{provides.repository}/"
    for name, component in provides.components.items():
        problems.extend(
            f"{name}: requires {dep}, which is not a component here"
            for dep in component.requires
            if ("/" not in dep or dep.startswith(prefix))
            and dep.removeprefix(prefix) not in provides.components
        )
    problems.extend(_cycle(provides.components, provides.repository))
    return problems


def rule_provides_required(
    root: Path, kind: str, config: dict[str, Any]
) -> list[str]:
    """Relata um repositório que deveria declarar `provides`.

    Um repositório de tipo VHDL precisa declarar a seção, para que um
    merge ou uma reescrita do `paths.yaml` que a apague falhe na
    checagem em vez de desligar em silêncio a regra `manifest`. A seção
    `tree` decide os outros casos com `require_provides`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.
    kind : str
        O tipo de repositório; os tipos VHDL exigem `provides` por
        padrão.
    config : dict of str to Any
        A seção `tree`, com o `require_provides` opcional.

    Returns
    -------
    list of str
        Um problema quando a seção é exigida e falta; uma seção que
        existe mas está malformada é assunto da regra `manifest`.
    """
    required = config.get("require_provides", kind in REQUIRED_KINDS)
    if required is not True:
        if required is not False:
            return ["tree.require_provides is true or false"]
        return []
    if _raw(root)[1] is not None:
        return []
    return [
        "paths.yaml declares no `provides`; this repository must list its"
        " components there (`tree.require_provides: false` opts out)"
    ]
