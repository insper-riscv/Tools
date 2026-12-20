"""Lê e confere os arquivos de catálogo de placa, família, chip e pinos."""

from riscv_tools.board_schema.board import parse_board
from riscv_tools.board_schema.buses import bus_signals
from riscv_tools.board_schema.catalog import Catalog, NotFoundError
from riscv_tools.board_schema.chip import parse_chip
from riscv_tools.board_schema.debug_pins import parse_debug_pins
from riscv_tools.board_schema.family import parse_family
from riscv_tools.board_schema.fields import SchemaError
from riscv_tools.board_schema.model import (
    Board,
    BusInstance,
    Chip,
    Family,
    IoRole,
    Pin,
    VideoAxis,
    VideoMode,
    VideoRole,
)
from riscv_tools.board_schema.pin_uses import PinUse, pin_uses
from riscv_tools.board_schema.pins import (
    bracketed,
    expand_group,
    group_count,
    parse_pins,
    role_count,
    role_signals,
)
from riscv_tools.board_schema.platform_fields import (
    IoNeed,
    PlatformBoardFields,
    declares_board,
    parse_platform_fields,
)
from riscv_tools.board_schema.platform_video import (
    PlatformVideo,
    read_platform_video,
)
from riscv_tools.board_schema.video import parse_video_modes

__all__ = [
    "Board",
    "BusInstance",
    "Catalog",
    "Chip",
    "Family",
    "IoNeed",
    "IoRole",
    "NotFoundError",
    "Pin",
    "PinUse",
    "PlatformBoardFields",
    "PlatformVideo",
    "SchemaError",
    "VideoAxis",
    "VideoMode",
    "VideoRole",
    "bracketed",
    "bus_signals",
    "declares_board",
    "expand_group",
    "group_count",
    "parse_board",
    "parse_chip",
    "parse_debug_pins",
    "parse_family",
    "parse_pins",
    "parse_platform_fields",
    "parse_video_modes",
    "pin_uses",
    "read_platform_video",
    "role_count",
    "role_signals",
]
