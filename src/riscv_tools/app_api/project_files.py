"""The files `new-project` wrote beside a platform, kept up to date.

Only a platform `new-project` created is touched: the `requires` of its
board component in `paths.yaml`, and the base and the `stdio` of its
`config.yaml`.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import yaml

from riscv_tools.app_api import yaml_doc
from riscv_tools.new_project.build import SOC
from riscv_tools.new_project.config_text import (
    base_config,
    runtime_sources,
)
from riscv_tools.new_project.platform_text import (
    CREATED_MARK,
    REPOSITORY,
)
from riscv_tools.new_project.register import PATHS_FILE, replace_requires
from riscv_tools.new_project.requires import top_requires
from riscv_tools.new_project.spec import SIMULATION
from riscv_tools.new_project.target_data import load_target

_BOARD = "_board"


def created_here(text: str) -> bool:
    """Tell whether `new-project` wrote a file."""
    return CREATED_MARK in text


def _component(document: dict[str, Any]) -> str | None:
    """Name the board component of a platform, if it is a project's."""
    repository, _, name = str(document.get("top", "")).partition("/")
    if repository != REPOSITORY or not name.endswith(_BOARD):
        return None
    return name


def _listed(text: str, name: str) -> list[str] | None:
    """Give the `requires` `paths.yaml` has for a component."""
    data: Any = yaml.safe_load(text)
    provides = cast("dict[str, Any]", data.get("provides") or {})
    if name not in provides:
        return None
    return [str(item) for item in provides[name].get("requires", [])]


def requires_update(
    root: Path, document: dict[str, Any], files: Mapping[str, str]
) -> str | None:
    """Work out the new `paths.yaml` for the rendered top.

    Parameters
    ----------
    root : Path
        The workspace root.
    document : dict of {str: Any}
        The platform, as JSON.
    files : Mapping of str to str
        The rendered board project; empty when it was not rendered.

    Returns
    -------
    str or None
        The new text, None when nothing has to change.
    """
    name = _component(document)
    paths = root / PATHS_FILE
    if name is None or not files or not paths.is_file():
        return None
    text = paths.read_text(encoding="utf-8")
    listed = _listed(text, name)
    own = (SOC, f"{name.removesuffix(_BOARD)}_map")
    wanted = top_requires(root, files, own)
    if listed is None or listed == list(wanted):
        return None
    return replace_requires(text, name, wanted)


def _ram_kind(document: dict[str, Any]) -> str:
    """Give the kind of the data memory of a platform."""
    memory = cast("dict[str, Any]", document.get("memory") or {})
    listed = cast("list[dict[str, Any]]", memory.get("data") or [])
    return str(listed[0].get("type", "")) if listed else ""


def _parameters(config: Any, root: Path, document: dict[str, Any]) -> None:
    """Turn on in the simulation top what the platform lists."""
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


def config_update(
    platform: Path, root: Path, document: dict[str, Any]
) -> str | None:
    """Work out the new `config.yaml` of a platform.

    Parameters
    ----------
    platform : Path
        The platform file.
    root : Path
        The workspace root.
    document : dict of {str: Any}
        The platform, as JSON.

    Returns
    -------
    str or None
        The new text, None when there is no `config.yaml` of
        `new-project` or nothing has to change.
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
    else:
        folder = platform.parent.relative_to(root).as_posix()
        up = "../" * (folder.count("/") + 1)
        config["extends"] = f"{up}{base_config(_ram_kind(document))}"
    if yaml_doc.to_json(config) == before:
        return None
    return yaml_doc.dump(config)
