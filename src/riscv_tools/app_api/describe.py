"""`describe`: everything the app needs to know about the base."""

from dataclasses import asdict
from pathlib import Path
from typing import Any

from riscv_tools import profiles, sources
from riscv_tools.app_api import base as app_base
from riscv_tools.app_api import memory_support
from riscv_tools.app_api.envelope import Problem, Reply
from riscv_tools.board_ports.overrides import ACCEPTED
from riscv_tools.board_schema import Board, Catalog, pin_uses, role_count
from riscv_tools.catalog_location import PLATFORM_FOLDER
from riscv_tools.extensions import TABLE
from riscv_tools.memory_map.core_profile import EXTRAS
from riscv_tools.memory_map.kinds import (
    EXTERNAL,
    GROUP_KINDS,
    KIND_TIMER,
    ExternalKind,
    Variant,
)
from riscv_tools.memory_map.segments import STORAGES
from riscv_tools.new_project import spec as project_spec
from riscv_tools.new_project.build import matrix_file
from riscv_tools.new_project.naming import SLUG_PATTERN
from riscv_tools.new_project.offered import json_block, offered
from riscv_tools.new_project.target_data import (
    BoardDefaults,
    Target,
    load_board_defaults,
    load_target,
    target_file,
)

# O que este Tools sabe fazer além do contrato inicial, para o app só
# oferecer o que existe.
FEATURES = ("project.migrate",)
_ROM_MULTIPLE = project_spec.SECTOR_BYTES * project_spec.BANK_COUNT
_GROUP_ROLES = ("leds", "switches", "keys", "display", "gpio")
# Os pinos de controle de fluxo, que só valem com o campo ligado.
_FLOW_PINS = ("cts", "rts")
_FLOW_FIELD = "opt_flow_control"
# Perfis que o `describe` oferece: a matriz tem mais de cem mil.
_OFFERED = 512


def _memories(board: Board, catalog: Catalog) -> dict[str, Any]:
    """Describe the memories of a board with their bytes."""
    found: dict[str, Any] = {}
    for kind, memory in board.memories.items():
        size = memory.bytes
        if kind == "sdram" and memory.chip:
            chip = catalog.load_chip(memory.chip)
            size = chip.words * chip.width // 8 * memory.chips
        found[kind] = {
            "chip": memory.chip,
            "chips": memory.chips,
            "bytes": size,
        }
    return found


def _defaults(target: Target, memories: BoardDefaults) -> dict[str, Any]:
    """Describe what a new project of a board starts with."""
    clocks = {
        name: {
            key: value
            for key, value in asdict(clock).items()
            if value is not None
        }
        for name, clock in target.clocks.items()
        if name != "mem" or memories.ram_kind == "sdram"
    }
    return {
        "core": {
            "type": target.xlen,
            "base": target.base,
            "extensions": [*target.extensions, *target.hints],
        },
        "memory": {
            "instructions": {
                "type": memories.rom_kind,
                "size_bytes": memories.instr_bytes,
            },
            "data": {
                "type": memories.ram_kind,
                "size_bytes": memories.data_bytes,
            },
        },
        "cache": {
            "icache_bits": target.icache_bits,
            "dcache_bits": target.dcache_bits,
        },
        "clocks": clocks,
        "console": target.console,
    }


def _offers(board: Board, target: Target) -> list[dict[str, Any]]:
    """List the peripherals a board offers."""
    return [
        {
            "offer": name,
            "key": offer.key,
            "kind": offer.block.get("kind"),
            "block": json_block(offer.block),
            "signals": list(offer.signals),
        }
        for name, offer in offered(board, target).items()
    ]


def _io(board: Board) -> dict[str, Any]:
    """Describe the roles of inputs and outputs."""
    return {
        name: {
            "signals": list(role.all_groups),
            "count": role_count(role),
            "active": role.active,
        }
        for name, role in board.io.items()
    }


def _board(
    catalog: Catalog, board: Board, storages: list[str]
) -> dict[str, Any]:
    """Describe what the catalog says of a board."""
    resources = board.resources
    video = board.video
    return {
        "name": board.board,
        "title": board.name,
        "family": board.family,
        "device": board.device,
        "speed_grade": board.speed_grade,
        "target_level": board.target_level,
        "resources": {
            "logic": {
                "unit": resources.logic.kind,
                "total": resources.logic.total,
            },
            "block_ram": {
                "kind": resources.block_ram.kind,
                "blocks": resources.block_ram.total,
                "bits_per_block": resources.block_ram.bits_per_block,
            },
        },
        "io": _io(board),
        "memories": _memories(board, catalog),
        "memory_support": memory_support.of_board(board, storages),
        "video": None
        if video is None
        else {
            "kind": video.kind,
            "default_mode": video.default_mode,
            "modes": list(video.modes),
        },
        "console": {
            "default": board.console.default,
            "uart_pins": bool(board.console.uart),
            "uart": list(board.console.uart),
        },
        "buses": {
            role: [
                {"chip": copy.chip, "pins": dict(copy.pins)} for copy in copies
            ]
            for role, copies in board.buses.items()
        },
    }


def _pins(catalog: Catalog, board: Board) -> dict[str, Any]:
    """Describe the pins of a board and its notes."""
    shared = catalog.load_conflicts(board.board, board)
    pins = catalog.load_pins(board.board, board)
    uses = pin_uses(board, pins)
    return {
        "pins": [
            {
                "name": pin.name,
                "pin": pin.pin,
                "direction": pin.direction,
                "io_standard": pin.io_standard,
                "confirmed": pin.confirmed,
                "conflict": pin.pin in shared,
                "free": uses[pin.name].free,
                "header": uses[pin.name].header,
                "header_index": uses[pin.name].index,
                "component": uses[pin.name].component,
            }
            for pin in pins
        ],
        "notes": list(board.notes),
    }


def _boards(
    workspace: Path,
    target: Target,
    detailed: str | None,
    storages: list[str],
) -> tuple[list[dict[str, Any]], list[Problem]]:
    """Describe every board of the catalog."""
    catalog = Catalog.for_root(workspace)
    found: list[dict[str, Any]] = []
    problems: list[Problem] = []
    for name in catalog.board_names():
        board = catalog.load_board(name)
        entry = _board(catalog, board, storages)
        entry["peripherals"] = _offers(board, target)
        try:
            memories = load_board_defaults(workspace, name)
            entry["defaults"] = _defaults(target, memories)
        except ValueError as error:
            entry["defaults"] = None
            problems.append(Problem("warning", str(error), "defaults"))
        if name == detailed:
            entry |= _pins(catalog, board)
        found.append(entry)
    return found, problems


def _valid(matrix: profiles.Spec) -> list[str]:
    """List the profiles to offer: a sample, since the matrix is large.

    The sample has each base, each extension alone and spread
    combinations, in the order of the matrix; `new-project` and
    `platform check` accept any valid name, listed or not.
    """
    order = {base.name: i for i, base in enumerate(matrix.bases)}
    names = [e.name for e in matrix.extensions]
    found = profiles.sample(matrix, _OFFERED)
    found.sort(
        key=lambda p: (
            order[p.base],
            len(p.extensions),
            tuple(names.index(n) for n in p.extensions),
        )
    )
    return [profile.name for profile in found]


def _parameters() -> list[dict[str, Any]]:
    """Describe the parameters of `core.parameters`."""
    return [
        {
            "name": parameter.name,
            "type": parameter.type,
            "values": list(parameter.values),
            "default": parameter.default,
            "comment": parameter.comment,
            "planned": parameter.planned,
            "planned_values": list(parameter.planned_values),
        }
        for parameter in TABLE.parameters
    ]


def _riscv_profiles() -> list[dict[str, Any]]:
    """Describe the profiles that `core.riscv_profile` accepts."""
    return [
        {
            "name": profile.name,
            "xlen": profile.xlen,
            "base": profile.base,
            "requires": list(profile.requires),
            "parameters": {
                name: list(values) for name, values in profile.parameters
            },
        }
        for profile in TABLE.riscv_profiles
    ]


def _extra_implies() -> dict[str, list[str]]:
    """List what each extra turns on, such as `C` with `Zca`."""
    found: dict[str, list[str]] = {}
    for name, implied in TABLE.implications():
        if name in EXTRAS:
            found.setdefault(name, []).append(implied)
    return found


def _profiles(workspace: Path) -> dict[str, Any]:
    """Describe the profiles of the core."""
    matrix = profiles.load_spec(matrix_file(workspace))
    names = {e.config_key: e.name for e in matrix.extensions if e.config_key}
    return {
        "bases": [base.name for base in matrix.bases],
        "extensions": [
            {
                "name": extension.name,
                "implies": [names.get(g, g) for g in extension.implies],
            }
            for extension in matrix.extensions
        ],
        "extras": list(EXTRAS),
        "extra_implies": _extra_implies(),
        "riscv_profiles": _riscv_profiles(),
        "parameters": _parameters(),
        "mutually_exclusive": [
            list(group) for group in matrix.mutually_exclusive
        ],
        "valid": _valid(matrix),
    }


def _fields(kind: ExternalKind) -> list[dict[str, Any]]:
    """Describe the fields a kind of external peripheral accepts."""
    found: list[dict[str, Any]] = []
    if kind.variant_field:
        found.append(
            {
                "name": kind.variant_field,
                "type": "choice",
                "choices": list(kind.variants),
                "default": kind.default_variant or None,
            }
        )
    for field in kind.fields:
        entry: dict[str, Any] = {"name": field.name, "type": field.type}
        if field.type == "int":
            entry["minimum"] = field.minimum
            entry["maximum"] = field.maximum or None
        if field.choices:
            entry["choices"] = list(field.choices)
        if field.only:
            entry["only"] = list(field.only)
        found.append(entry)
    return found


def _pin_list(kind: ExternalKind, variant: Variant) -> list[dict[str, Any]]:
    """Describe the pins of one entity of a kind."""
    flags = {field.name for field in kind.fields}
    found: list[dict[str, Any]] = []
    for pin in variant.pins:
        entry: dict[str, Any] = {
            "name": pin.name,
            "direction": pin.direction,
            "accepts": list(ACCEPTED[pin.direction]),
            "required": pin.required,
            "width": pin.width,
        }
        if pin.name in _FLOW_PINS and _FLOW_FIELD in flags:
            entry["when"] = _FLOW_FIELD
        found.append(entry)
    return found


def _pins_by_variant(kind: ExternalKind) -> dict[str, list[dict[str, Any]]]:
    """Describe the pins of a kind, by the value of the variant."""
    return {
        name: _pin_list(kind, variant)
        for name, variant in kind.variants.items()
        if variant.pins
    }


def _kinds() -> list[dict[str, Any]]:
    """Describe the kinds `peripherals` accepts."""
    found: list[dict[str, Any]] = [
        {
            "kind": kind,
            "roles": list(_GROUP_ROLES) if kind == "gpio" else ["display"],
            "fields": [],
        }
        for kind in GROUP_KINDS
    ]
    found.append({"kind": KIND_TIMER, "roles": [], "fields": []})
    return found + [
        {
            "kind": name,
            "roles": [kind.role],
            "fields": _fields(kind),
            "pins": _pins_by_variant(kind),
        }
        for name, kind in EXTERNAL.items()
    ]


def _boardless(workspace: Path, name: str) -> dict[str, Any]:
    """Describe what a project without a board starts with and has."""
    target = load_target(workspace, name)
    memories = target.memories
    return {
        "defaults": {
            "instr_bytes": memories.instr_bytes if memories else None,
            "data_bytes": memories.data_bytes if memories else None,
            "icache_bits": target.icache_bits,
            "dcache_bits": target.dcache_bits,
        },
        "peripherals": [
            {
                "offer": name,
                "key": offer.key,
                "kind": offer.block.get("kind"),
                "block": json_block(offer.block),
                "signals": [],
            }
            for name, offer in offered(None, target).items()
        ],
    }


def _targets(workspace: Path) -> list[dict[str, Any]]:
    """List the targets of a project.

    A target without a board is available when the `Platform` has its
    file.
    """
    found: list[dict[str, Any]] = []
    for name in project_spec.TARGETS:
        available = name in project_spec.AVAILABLE_TARGETS
        needs_board = name == project_spec.FPGA
        entry: dict[str, Any] = {"name": name, "needs_board": needs_board}
        if not needs_board:
            available = available and target_file(workspace, name).is_file()
            if available:
                entry |= _boardless(workspace, name)
        found.append({**entry, "available": available})
    return found


def _storages(workspace: Path) -> list[str]:
    """List where a base can keep an emulated or on-chip memory.

    `lut` needs a `Memory` that provides the memory in logic and the
    instruction memory in logic.
    """
    try:
        found = sources.workspace(workspace).get("Memory")
    except sources.SourcesError:
        return ["block"]
    has_lut = found is not None and {"lut_ram", "lut_flash"} <= set(
        found[1].components
    )
    return list(STORAGES) if has_lut else ["block"]


def describe(workspace: Path, kind: str, board: str | None) -> Reply:
    """Describe a base or the base of a project.

    Parameters
    ----------
    workspace : Path
        Folder that mounts the `Platform` and the modules.
    kind : str
        `base` or `workspace`.
    board : str or None
        A board whose pins and notes are added.

    Returns
    -------
    Reply
        The fields of the contract.
    """
    target = load_target(workspace, "fpga")
    storages = _storages(workspace)
    boards, problems = _boards(workspace, target, board, storages)
    return Reply(
        {
            "source": {
                "kind": kind,
                "path": str(workspace.resolve()),
                "platform_commit": app_base.commit_of(
                    workspace / PLATFORM_FOLDER
                ),
            },
            "features": list(FEATURES),
            "targets": _targets(workspace),
            "limits": {
                "emulated_storage": storages,
                "onchip_storage": storages,
                "boot_storage": storages,
                "instr_multiple_bytes": _ROM_MULTIPLE,
                # Os bancos A/B de uma memória que não se apaga vêm
                # em múltiplos disto; a NOR segue o setor dela.
                "bank_step_bytes": 1024,
                "data_multiple_bytes": project_spec.SECTOR_BYTES,
                "name_pattern": f"^{SLUG_PATTERN}$",
                "peripheral_pins": True,
                # A primeira memória de instruções pode ficar no
                # núcleo com as seguintes no barramento.
                "onchip_first_with_bus": True,
                # Cada memória de dados tem a base livre, em
                # qualquer ordem, com buracos (leem zero).
                "data_free_base": True,
                "data_holes": True,
            },
            "boards": boards,
            "profiles": _profiles(workspace),
            "peripheral_kinds": _kinds(),
        },
        tuple(problems),
    )
