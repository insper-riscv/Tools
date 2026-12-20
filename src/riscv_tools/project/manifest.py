"""O arquivo que diz aos comandos em qual projeto eles trabalham."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.config_files import load_yaml
from riscv_tools.new_project.naming import check_slug

PROJECT_FILE = "project.yaml"


@dataclass(frozen=True)
class Manifest:
    """O que uma pasta de projeto lembra sobre si mesma.

    Parameters
    ----------
    name : str
        Nome do projeto como a pessoa o digitou.
    slug : str
        Identificador derivado do nome; ele nomeia a plataforma, a pasta
        e os arquivos.
    board : str
        Placa do catálogo sobre a qual a plataforma é construída.
    repo : str
        Pasta do workspace, a partir do projeto.
    platform : str
        Pasta da plataforma, a partir do checkout.
    """

    name: str
    slug: str
    board: str
    repo: str
    platform: str

    def repo_path(self, project: Path) -> Path:
        """Localiza o checkout.

        Parameters
        ----------
        project : Path
            A pasta do projeto.

        Returns
        -------
        Path
            O workspace.
        """
        return project / self.repo

    def has_platform_base(self, project: Path) -> bool:
        """Diz se o workspace monta a base Platform.

        Um projeto assim compila e programa com o próprio `config.yaml`;
        um mais antigo tem um clone do `Insper-RISC-V` sem a base e usa
        o `Tests`. Só o workspace do projeto conta, não o layout do
        repositório `Tests`.

        Parameters
        ----------
        project : Path
            A pasta do projeto.

        Returns
        -------
        bool
            True quando `Platform/paths.yaml` está no workspace.
        """
        return (self.repo_path(project) / "Platform/paths.yaml").is_file()

    def config_path(self) -> str:
        """Nomeia o `config.yaml` da plataforma, a partir do checkout.

        Returns
        -------
        str
            O caminho do arquivo.
        """
        return f"{self.platform}/config.yaml"


def write_manifest(project: Path, manifest: Manifest) -> Path:
    """Grava o manifesto de um projeto.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O que gravar.

    Returns
    -------
    Path
        O arquivo que foi gravado.
    """
    path = project / PROJECT_FILE
    fields = {
        "name": manifest.name,
        "slug": manifest.slug,
        "board": manifest.board,
        "repo": manifest.repo,
        "platform": manifest.platform,
    }
    path.write_text(
        yaml.safe_dump(fields, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def read_manifest(path: Path) -> Manifest:
    """Lê um manifesto.

    Parameters
    ----------
    path : Path
        O `project.yaml`.

    Returns
    -------
    Manifest
        Os campos do arquivo.

    Raises
    ------
    ValueError
        Se o arquivo não é YAML válido, não é um mapeamento ou não tem
        um campo.
    """
    data = load_yaml(path)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: not a YAML mapping")
    fields = cast(dict[str, Any], data)
    missing = [
        k for k in ("name", "board", "repo", "platform") if k not in fields
    ]
    if missing:
        raise ValueError(f"{path}: missing {', '.join(missing)}")
    slug = check_slug(str(fields.get("slug", fields["name"])))
    return Manifest(
        str(fields["name"]),
        slug,
        str(fields["board"]),
        str(fields["repo"]),
        str(fields["platform"]),
    )


def find_manifest(start: Path) -> tuple[Path, Manifest]:
    """Acha o projeto que contém uma pasta.

    Parameters
    ----------
    start : Path
        Uma pasta dentro do projeto, ou o próprio projeto.

    Returns
    -------
    tuple of (Path, Manifest)
        A pasta do projeto e o manifesto dele.

    Raises
    ------
    FileNotFoundError
        Se nenhuma pasta de `start` até a raiz tem um `project.yaml`.
    """
    for folder in (start, *start.parents):
        if (folder / PROJECT_FILE).is_file():
            return folder, read_manifest(folder / PROJECT_FILE)
    raise FileNotFoundError(
        f"no {PROJECT_FILE} from {start} upwards; create the project "
        "with `riscv-tools new-project`"
    )
