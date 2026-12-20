"""Resolve os arquivos de um alvo a partir dos manifestos `provides`.

O alvo é um componente. As dependências dele vêm primeiro, em
profundidade e na ordem em que o manifesto as lista, depois os arquivos
próprios na ordem listada, e nenhum arquivo aparece duas vezes. Os
manifestos pesquisados são o da própria raiz e os dos repositórios
montados abaixo dela (os submódulos do `.gitmodules` e os abaixo deles,
e `src/common`).

Uma unidade que a plataforma gera no lugar de uma padrão tem o mesmo
nome de arquivo nas duas: o `config_pkg.vhd` do Common-Components (o
pacote padrão de constantes) e o que a plataforma gera. A lista guarda
um arquivo para cada um desses nomes, o gerado, no lugar em que o padrão
seria analisado, de modo que toda unidade que usa o pacote continua
vindo depois dele.

Uma variante troca componentes inteiros pelos de um alvo que não pode
usar o padrão: a variante `asic` usa as memórias e os pinos de E/S
feitos de macros no lugar dos feitos de FPGA ou de código
comportamental. Os componentes que requerem o trocado não mudam.
"""

import os
import posixpath
from dataclasses import dataclass, field
from pathlib import Path

from riscv_tools.repo_walk import nested_submodule_paths
from riscv_tools.tree_check.manifest import (
    Component,
    Provides,
    load_provides,
)

# Os arquivos que a plataforma gera no lugar do padrão do repositório de
# componentes comuns, e o repositório que traz o padrão.
SWAPPABLE = frozenset({"config_pkg.vhd"})
DEFAULT_REPOSITORY = "Common-Components"
# Para cada variante, o componente que entra no lugar de outro do mesmo
# repositório.
VARIANTS: dict[str, dict[tuple[str, str], str]] = {
    "asic": {
        ("Memory", "block_ram"): "block_ram_asic",
        ("Peripherals", "gpio_pads"): "gpio_pads_asic",
    },
}


class SourcesError(ValueError):
    """Um alvo ou dependência que nenhum manifesto declara."""


def _mounts(root: Path) -> list[Path]:
    """Lista as pastas abaixo da raiz que podem conter um repositório.

    Parameters
    ----------
    root : Path
        A raiz do workspace.

    Returns
    -------
    list of Path
        Os caminhos dos submódulos do `.gitmodules` e dos submódulos
        abaixo deles (`Platform/Core` numa raiz que só tem a
        `Platform`), e então `src/common`.
    """
    found = [root / path for path in sorted(nested_submodule_paths(root))]
    found.append(root / "src" / "common")
    return found


def workspace(root: Path) -> dict[str, tuple[Path, Provides]]:
    """Carrega os manifestos da raiz e dos repositórios abaixo dela.

    Parameters
    ----------
    root : Path
        A raiz do workspace.

    Returns
    -------
    dict of str to tuple of (Path, Provides)
        A pasta e o manifesto de cada repositório, indexados pelo nome
        do repositório; a raiz vem primeiro, e um repositório visto duas
        vezes mantém a primeira pasta.

    Raises
    ------
    SourcesError
        Se um manifesto estiver malformado.
    """
    found: dict[str, tuple[Path, Provides]] = {}
    for folder in (root, *_mounts(root)):
        mount = folder.relative_to(root).as_posix() == "src/common"
        provides, problems = load_provides(
            folder, "Common-Components" if mount else None
        )
        if problems:
            raise SourcesError(
                f"{folder}: invalid provides: {'; '.join(problems)}"
            )
        if provides is not None:
            found.setdefault(provides.repository, (folder, provides))
    return found


def _split(name: str, current: str) -> tuple[str, str]:
    """Separa `<repositório>/<componente>`, usando o atual como padrão.

    Parameters
    ----------
    name : str
        O componente como escrito.
    current : str
        O repositório em que o nome foi escrito.

    Returns
    -------
    tuple of (str, str)
        O repositório e o componente.
    """
    repository, _, component = name.rpartition("/")
    return (repository or current), component


def _lookup(
    repositories: dict[str, tuple[Path, Provides]],
    repository: str,
    component: str,
) -> tuple[Path, Component]:
    """Acha um componente nos repositórios carregados.

    Parameters
    ----------
    repositories : dict of str to tuple of (Path, Provides)
        A pasta e o manifesto de cada repositório.
    repository : str
        O repositório em que o componente é esperado.
    component : str
        O nome do componente.

    Returns
    -------
    tuple of (Path, Component)
        A pasta do repositório e o componente.

    Raises
    ------
    SourcesError
        Se o repositório não estiver carregado ou não declarar o
        componente.
    """
    if repository not in repositories:
        raise SourcesError(f"repository {repository} not found")
    folder, provides = repositories[repository]
    if component not in provides.components:
        raise SourcesError(f"{repository}/{component} not declared")
    return folder, provides.components[component]


@dataclass
class _Listing:
    """Os arquivos já listados e as posições dos substituíveis.

    Um arquivo de `SWAPPABLE` divide uma posição com os outros do mesmo
    nome: o de um repositório que não é o padrão toma a posição do
    padrão, e o padrão nunca toma a posição de outro.
    """

    paths: list[str] = field(default_factory=list[str])
    slots: dict[str, tuple[int, str]] = field(
        default_factory=dict[str, tuple[int, str]]
    )

    def add(self, path: str, repository: str) -> None:
        """Adiciona um arquivo, a menos que já esteja listado.

        Parameters
        ----------
        path : str
            O caminho relativo à raiz do workspace, em formato POSIX.
        repository : str
            O repositório do componente que lista o arquivo.
        """
        name = posixpath.basename(path)
        if name not in SWAPPABLE:
            if path not in self.paths:
                self.paths.append(path)
            return
        if name not in self.slots:
            self.slots[name] = (len(self.paths), repository)
            self.paths.append(path)
        elif repository != DEFAULT_REPOSITORY:
            index = self.slots[name][0]
            self.paths[index] = path
            self.slots[name] = (index, repository)


class _Walk:
    """A caminhada em profundidade pelos componentes dos manifestos.

    Uma caminhada começa sem nada visitado.

    Parameters
    ----------
    repositories : dict of str to tuple of (Path, Provides)
        A pasta e o manifesto de cada repositório.
    root : Path
        A raiz do workspace, à qual os caminhos são relativos.
    swaps : dict of tuple of (str, str) to str
        Os componentes que a variante substitui.
    """

    def __init__(
        self,
        repositories: dict[str, tuple[Path, Provides]],
        root: Path,
        swaps: dict[tuple[str, str], str],
    ) -> None:
        self.swaps = swaps
        self.repositories = repositories
        self.root = root
        self.listing = _Listing()
        self.needs: set[str] = set()
        self.done: set[tuple[str, str]] = set()
        self.active: list[tuple[str, str]] = []

    @property
    def result(self) -> list[str]:
        """Os arquivos listados, com as dependências primeiro."""
        return self.listing.paths

    def files(self) -> list[str]:
        """Lista os arquivos da caminhada.

        Returns
        -------
        list of str
            Uma cópia dos caminhos relativos à raiz do workspace, na
            ordem em que a caminhada chegou a eles.
        """
        return list(self.result)

    def visit(self, repository: str, component: str) -> None:
        """Adiciona um componente depois das dependências dele.

        Parameters
        ----------
        repository : str
            O repositório do componente.
        component : str
            O nome do componente.

        Raises
        ------
        SourcesError
            Se o componente faltar ou fizer parte de um ciclo.
        """
        component = self.swaps.get((repository, component), component)
        key = (repository, component)
        if key in self.done:
            return
        if key in self.active:
            raise SourcesError(f"cycle at {repository}/{component}")
        folder, item = _lookup(self.repositories, repository, component)
        self.active.append(key)
        for dep in item.requires:
            self.visit(*_split(dep, repository))
        self.active.pop()
        self.done.add(key)
        self.needs.update(item.needs)
        for path in item.sources:
            relative = Path(os.path.relpath(folder / path, self.root))
            self.listing.add(relative.as_posix(), repository)


def _swaps(variant: str) -> dict[tuple[str, str], str]:
    """Dá as substituições de uma variante; nenhuma se for vazia."""
    if not variant:
        return {}
    if variant not in VARIANTS:
        raise SourcesError(
            f"unknown variant {variant!r}; known: {', '.join(VARIANTS)}"
        )
    return VARIANTS[variant]


def _walked(root: Path, targets: list[str], variant: str = "") -> _Walk:
    """Percorre os componentes dos alvos, com as dependências primeiro.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    targets : list of str
        Componentes como `<repositório>/<componente>`; um nome sozinho
        quer dizer o repositório da raiz.
    variant : str, optional
        Uma chave de `VARIANTS`; vazio usa os componentes como listados.

    Returns
    -------
    _Walk
        A caminhada terminada, que guarda os arquivos e os tipos de
        recurso de placa do fecho.

    Raises
    ------
    SourcesError
        Se um repositório ou componente não for achado, houver um ciclo
        ou a variante for desconhecida.
    """
    repositories = workspace(root)
    if not repositories:
        raise SourcesError(f"no provides manifest found under {root}")
    own = next(iter(repositories))
    walk = _Walk(repositories, root, _swaps(variant))
    for target in targets:
        walk.visit(*_split(target, own))
    return walk


def ordered_sources(
    root: Path, targets: list[str], variant: str = ""
) -> list[str]:
    """Lista os arquivos dos alvos, com as dependências primeiro.

    Parameters
    ----------
    root : Path
        A raiz do workspace; os caminhos devolvidos são relativos a ela.
    targets : list of str
        Componentes como `<repositório>/<componente>`; um nome sozinho
        quer dizer o repositório da raiz.
    variant : str, optional
        Uma chave de `VARIANTS`; vazio usa os componentes como listados.

    Returns
    -------
    list of str
        Os arquivos em ordem de análise, sem repetição, em formato
        POSIX.

    Raises
    ------
    SourcesError
        Se um repositório ou componente não for achado, houver um ciclo
        ou a variante for desconhecida.
    """
    return _walked(root, targets, variant).files()


def closure_needs(root: Path, targets: list[str]) -> list[str]:
    """Lista os tipos de recurso de placa que o fecho dos alvos precisa.

    É a mesma caminhada de `ordered_sources`, então os `needs` vêm dos
    componentes que seriam analisados, os alvos e tudo o que eles
    requerem.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    targets : list of str
        Componentes como `<repositório>/<componente>`; um nome sozinho
        quer dizer o repositório da raiz.

    Returns
    -------
    list of str
        A união dos `needs` de todos os componentes, ordenada.

    Raises
    ------
    SourcesError
        Se um repositório ou componente não for achado ou houver um
        ciclo.
    """
    return sorted(_walked(root, targets).needs)
