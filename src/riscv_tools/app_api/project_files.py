"""The files `new-project` wrote beside a platform, kept up to date.

Only a platform `new-project` created is touched: the `requires` of its
board component in `paths.yaml`, the base, the `stdio` and the
instruction memory bank of its `config.yaml`, and the header of the
banks in its `boot_memory.S`.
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
    """Tell whether `new-project` wrote a file."""
    return CREATED_MARK in text


def _component(document: dict[str, Any]) -> str | None:
    """Name the board component of a platform, if it is a project's."""
    repository, _, name = str(document.get("top", "")).partition("/")
    if repository != REPOSITORY or not name.endswith(_BOARD):
        return None
    return name


def listed_requires(text: str, name: str) -> list[str] | None:
    """Give the `requires` `paths.yaml` has for a component.

    Raises
    ------
    ValueError
        The text is not YAML or does not have the shape of the file.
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
    listed = listed_requires(text, name)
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


def _clock_env(config: Any, document: dict[str, Any]) -> None:
    """Follow the clocks of an ASIC platform in its simulation."""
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
    """Work out the new `boot_memory.S` when the banks turn on or off.

    Parameters
    ----------
    platform : Path
        The platform file.
    document : dict of {str: Any}
        The platform, as JSON.
    switched : bool
        Whether the banks just turned on or off.

    Returns
    -------
    str or None
        The new text, None when there is no `boot_memory.S` of
        `new-project` or nothing has to change.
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
    """Work out the new `config.yaml` of a platform.

    Parameters
    ----------
    platform : Path
        The platform file.
    root : Path
        The workspace root.
    document : dict of {str: Any}
        The platform, as JSON.
    switched : bool, optional
        Whether the banks of the instruction memory just turned on or
        off.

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
