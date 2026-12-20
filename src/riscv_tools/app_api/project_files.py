"""Mantém em dia os arquivos que o `new-project` escreveu.

São os arquivos ao lado da plataforma. Só se mexe numa plataforma que o
`new-project` criou, no `requires` do componente de placa em
`paths.yaml`, na base, no `stdio` e no banco da memória de instruções do
`config.yaml` e no cabeçalho dos bancos em `boot_memory.S`.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.app_api import yaml_doc
from riscv_tools.app_api.bank_choice import (
    follow_boot_memory,
    follow_config,
    has_banks,
)
from riscv_tools.new_project.asic_design import section
from riscv_tools.new_project.build import SOC
from riscv_tools.new_project.config_text import (
    asic_clock_env,
    base_config,
    runtime_sources,
)
from riscv_tools.new_project.platform_text import (
    CREATED_MARK,
    REPOSITORY,
)
from riscv_tools.new_project.register import PATHS_FILE, replace_requires
from riscv_tools.new_project.requires import top_requires
from riscv_tools.new_project.spec import ASIC, SIMULATION
from riscv_tools.new_project.target_data import load_target

_BOARD = "_board"
BOOT_SOURCE = "runtime/boot_memory.S"


def created_here(text: str) -> bool:
    """Diz se o `new-project` escreveu um arquivo."""
    return CREATED_MARK in text


def _component(document: dict[str, Any]) -> str | None:
    """Nomeia o componente de placa de uma plataforma de projeto."""
    repository, _, name = str(document.get("top", "")).partition("/")
    if repository != REPOSITORY or not name.endswith(_BOARD):
        return None
    return name


def listed_requires(text: str, name: str) -> list[str] | None:
    """Dá o `requires` que `paths.yaml` tem para um componente.

    Raises
    ------
    ValueError
        O texto não é YAML ou não tem o formato do arquivo.
    """
    try:
        data: object = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"paths.yaml: invalid YAML: {error}") from error
    if not isinstance(data, dict):
        raise ValueError("paths.yaml: not a YAML mapping")
    empty = cast("dict[str, Any]", {})
    provides: object = cast("dict[str, Any]", data).get("provides", empty)
    if provides is None:
        provides = empty
    if not isinstance(provides, dict):
        raise ValueError("paths.yaml: provides is not a mapping")
    entry = cast("dict[str, Any]", provides).get(name)
    if entry is None:
        return None
    if not isinstance(entry, dict):
        raise ValueError(f"paths.yaml: provides.{name} is not a mapping")
    requires: object = cast("dict[str, Any]", entry).get("requires")
    if requires is None:
        return []
    if not isinstance(requires, list):
        raise ValueError(f"paths.yaml: provides.{name}.requires is not a list")
    return [str(item) for item in cast("list[object]", requires)]


def requires_update(
    root: Path, document: dict[str, Any], files: Mapping[str, str]
) -> str | None:
    """Calcula o novo `paths.yaml` para o topo renderizado.

    Parameters
    ----------
    root : Path
        A raiz do workspace.
    document : dict of {str: Any}
        A plataforma, como JSON.
    files : Mapping of str to str
        O projeto de placa renderizado, vazio quando não foi.

    Returns
    -------
    str or None
        O novo texto, ou None quando nada precisa mudar.
    """
    name = _component(document)
    paths = root / PATHS_FILE
    if name is None or not files or not paths.is_file():
        return None
    text = paths.read_text(encoding="utf-8")
    listed = listed_requires(text, name)
    own = (SOC, f"{name.removesuffix(_BOARD)}_map")
    wanted = top_requires(root, files, own)
    if listed is None or listed == list(wanted):
        return None
    return replace_requires(text, name, wanted)


def _ram_kind(document: dict[str, Any]) -> str:
    """Dá o tipo da memória de dados de uma plataforma."""
    memory = cast("dict[str, Any]", document.get("memory") or {})
    listed = cast("list[dict[str, Any]]", memory.get("data") or [])
    return str(listed[0].get("type", "")) if listed else ""


def _parameters(config: Any, root: Path, document: dict[str, Any]) -> None:
    """Liga no topo de simulação o que a plataforma lista."""
    peripherals = cast("dict[str, Any]", document.get("peripherals") or {})
    target = load_target(root, SIMULATION)
    sim: Any = config.get("sim") or {}
    parameters: Any = sim.get("parameters") or yaml_doc.to_yaml({})
    generics = {
        entry.parameter: entry.key
        for entry in target.peripherals.values()
        if entry.parameter
    }
    for parameter, key in generics.items():
        parameters.pop(parameter, None)
        if key in peripherals:
            parameters[parameter] = "true"
    if parameters:
        sim["parameters"] = parameters
    else:
        sim.pop("parameters", None)
    config["sim"] = sim


def _clock_env(config: Any, document: dict[str, Any]) -> None:
    """Acompanha na simulação os relógios de uma plataforma ASIC."""
    clocks = section(document, "clocks")
    wanted = {
        role: (
            float(section(clocks, role).get("mhz", 0)),
            int(section(clocks, role).get("phase_ps", 0)),
        )
        for role in ("core", "fetch")
    }
    sim: Any = config.get("sim") or {}
    env: Any = sim.get("env") or yaml_doc.to_yaml({})
    env.update(asic_clock_env(wanted))
    sim["env"] = env
    config["sim"] = sim


def boot_memory_update(
    platform: Path, document: dict[str, Any], switched: bool
) -> str | None:
    """Calcula o novo `boot_memory.S` quando os bancos mudam.

    Parameters
    ----------
    platform : Path
        O arquivo de plataforma.
    document : dict of {str: Any}
        A plataforma, como JSON.
    switched : bool
        Se os bancos acabaram de ligar ou desligar.

    Returns
    -------
    str or None
        O novo texto, ou None quando não há `boot_memory.S` do
        `new-project` ou nada precisa mudar.
    """
    path = platform.parent / BOOT_SOURCE
    if not switched or not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if not created_here(text):
        return None
    new = follow_boot_memory(text, has_banks(document))
    return None if new == text else new


def config_update(
    platform: Path,
    root: Path,
    document: dict[str, Any],
    *,
    switched: bool = False,
) -> str | None:
    """Calcula o novo `config.yaml` de uma plataforma.

    Parameters
    ----------
    platform : Path
        O arquivo de plataforma.
    root : Path
        A raiz do workspace.
    document : dict of {str: Any}
        A plataforma, como JSON.
    switched : bool, optional
        Se os bancos da memória de instruções acabaram de ligar ou
        desligar.

    Returns
    -------
    str or None
        O novo texto, ou None quando não há `config.yaml` do
        `new-project` ou nada precisa mudar.
    """
    path = platform.parent / "config.yaml"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if not created_here(text):
        return None
    config = yaml_doc.load(text)
    before = yaml_doc.to_json(config)
    console = str(document.get("console", "jtag"))
    paths: Any = config.get("paths") or {}
    paths["sources"] = yaml_doc.to_yaml(list(runtime_sources(console)))
    config["paths"] = paths
    if document.get("target") == SIMULATION:
        _parameters(config, root, document)
    elif document.get("target") == ASIC:
        _clock_env(config, document)
    else:
        folder = platform.parent.relative_to(root).as_posix()
        up = "../" * (folder.count("/") + 1)
        config["extends"] = f"{up}{base_config(_ram_kind(document))}"
    if switched:
        follow_config(config, document)
    if yaml_doc.to_json(config) == before:
        return None
    return yaml_doc.dump(config)
