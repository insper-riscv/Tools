"""Os comandos que um projeto executa, montados pelo manifesto dele."""

import sys
from pathlib import Path

from riscv_tools.project.manifest import Manifest

STOP_AFTER = ("map", "fit", "sta")
TESTS_FOLDER = "Tests"
_MODULE = [sys.executable, "-m", "riscv_tools.cli"]


def _program(project: Path, manifest: Manifest, *args: str) -> list[str]:
    """Monta um comando `program` para a plataforma do projeto.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    *args : str
        Opções e argumentos de `program`.

    Returns
    -------
    list of str
        O comando; execute-o com o checkout como pasta de trabalho.
    """
    return [
        *_MODULE,
        "--root",
        str(manifest.repo_path(project)),
        "--config",
        manifest.config_path(),
        "--board",
        manifest.board,
        "program",
        *args,
    ]


def build_command(
    project: Path, manifest: Manifest, stop_after: str
) -> list[str]:
    """Monta o comando que compila o projeto Quartus.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    stop_after : str
        A última etapa do Quartus a rodar: `map`, `fit` ou `sta`.

    Returns
    -------
    list of str
        O comando; ele não programa a placa.

    Raises
    ------
    ValueError
        Se `stop_after` não é uma etapa conhecida, ou o projeto não tem
        placa, como uma simulação ou um ASIC.
    """
    if not manifest.board:
        raise ValueError("this project has no board to build for")
    if stop_after not in STOP_AFTER:
        raise ValueError(
            f"--stop-after must be one of {', '.join(STOP_AFTER)}"
        )
    return _program(project, manifest, "--stop-after", stop_after)


def config_of_tests(project: Path, manifest: Manifest) -> Path:
    """Localiza a config do repositório `Tests` para a plataforma.

    Programar a placa com uma imagem exige a pasta de build que só a
    configuração do `Tests` nomeia, então o `flash` roda com ela.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.

    Returns
    -------
    Path
        O `config.<slug>.yaml` sob `Tests/tools/riscv_build`.
    """
    return (
        project
        / TESTS_FOLDER
        / "tools/riscv_build"
        / f"config.{manifest.slug}.yaml"
    )


def flash_folder(project: Path, manifest: Manifest) -> Path:
    """Localiza a pasta em que a programação da placa roda.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.

    Returns
    -------
    Path
        O workspace de um projeto sobre a base Platform, ou a pasta
        `Tests` de um mais antigo.
    """
    if manifest.has_platform_base(project):
        return manifest.repo_path(project)
    return project / TESTS_FOLDER


def flash_command(project: Path, manifest: Manifest, image: Path) -> list[str]:
    """Monta o comando que programa a placa com uma imagem.

    A placa fica travada enquanto ele roda, esperando se outra pessoa
    estiver com ela. Um projeto sobre a base Platform programa com a
    própria configuração; um mais antigo, com a configuração do `Tests`,
    que nomeia a pasta de build em que o `.mif` é mesclado.

    Parameters
    ----------
    project : Path
        A pasta do projeto.
    manifest : Manifest
        O projeto.
    image : Path
        O `.mif` do programa.

    Returns
    -------
    list of str
        O comando; execute-o na pasta que `flash_folder` indica.

    Raises
    ------
    FileNotFoundError
        Se a configuração do `Tests` de um projeto antigo ainda não
        existe.
    ValueError
        Se o projeto não tem placa, como uma simulação ou um ASIC.
    """
    if not manifest.board:
        raise ValueError("this project has no board to program")
    folder = flash_folder(project, manifest)
    if manifest.has_platform_base(project):
        config = manifest.config_path()
    else:
        tests = config_of_tests(project, manifest)
        if not tests.is_file():
            raise FileNotFoundError(
                f"{tests} does not exist; prepare Tests first "
                "(`riscv-tools project help`, steps 1 to 3)"
            )
        config = str(tests)
    return [
        *_MODULE,
        "board",
        "lock",
        "--board",
        manifest.board,
        "--wait",
        "--",
        *_MODULE,
        "--root",
        str(folder),
        "--config",
        config,
        "--board",
        manifest.board,
        "program",
        str(image.resolve()),
    ]
