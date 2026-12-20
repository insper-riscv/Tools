"""O VLNV de um componente, formado por vendor, library, name e version.

O vendor é o domínio do projeto, a library é o nome curto do
repositório, o name é a entidade e a version é a do repositório. A regra
SCR 1.1 (IEEE Std 1685-2022, anexo B) exige que o VLNV de cada documento
seja único, e o nome do arquivo o carrega.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from riscv_tools.ipxact.model import ExtractError

VENDOR = "insper.edu.br"
LIBRARIES = {
    "Common-Components": "common",
    "Core": "core",
    "Memory": "memory",
    "Peripherals": "peripherals",
    "Insper-RISC-V": "top",
    "Platform": "platform",
}


@dataclass(frozen=True)
class Vlnv:
    """O identificador de um documento IP-XACT.

    Parameters
    ----------
    vendor : str
        O domínio do vendor.
    library : str
        A biblioteca, uma por repositório.
    name : str
        O nome do documento.
    version : str
        A versão do documento.
    """

    vendor: str
    library: str
    name: str
    version: str

    def file_name(self, kind: str) -> str:
        """Dá o nome de arquivo de um documento deste VLNV.

        Parameters
        ----------
        kind : str
            O tipo de documento (`component`, `design`, ...).

        Returns
        -------
        str
            `<name>.<version>.<kind>.xml`.
        """
        return f"{self.name}.{self.version}.{kind}.xml"


def library_of(repository: str) -> str:
    """Dá o nome da biblioteca de um repositório."""
    return LIBRARIES.get(repository, repository.lower())


def repository_version(root: Path) -> str:
    """Lê a versão de um repositório no seu `pyproject.toml`.

    Parameters
    ----------
    root : Path
        A raiz do repositório.

    Returns
    -------
    str
        O valor de `project.version`.

    Raises
    ------
    ExtractError
        Se faltar o arquivo ou a versão.
    """
    manifest = root / "pyproject.toml"
    if not manifest.is_file():
        raise ExtractError(f"{manifest} not found: no version for the VLNV")
    version = (
        tomllib.loads(manifest.read_text()).get("project", {}).get("version")
    )
    if not isinstance(version, str):
        raise ExtractError(f"{manifest} has no project.version")
    return version
