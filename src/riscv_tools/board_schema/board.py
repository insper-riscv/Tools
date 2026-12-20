"""Lê um arquivo de placa (`boards/<board>/board.yaml`)."""

import re
from typing import Any

from riscv_tools.board_schema.buses import parse_buses
from riscv_tools.board_schema.connectors import parse_connectors
from riscv_tools.board_schema.fields import Section, raise_if
from riscv_tools.board_schema.model import (
    Board,
    BoardFiles,
    BoardIdentity,
    BoardIo,
    Capacity,
    ClockInput,
    Clocks,
    Console,
    IoRole,
    Jtag,
    JtagDevice,
    MemoryDevice,
    Resources,
    UsbId,
    VideoRole,
)
from riscv_tools.board_schema.video import parse_video_role

CONFIRMATIONS = ("manual", "repo", "inferred", "measured")
LEVELS = ("N0", "N1", "N2", "N3", "N4")
CABLES = ("usb-blaster", "usb-blaster-ii", "samd21-usbblaster", "external")
GENERAL_ROLES = ("gpio", "ex_io", "hsmc", "clock_extra")
IO_ROLES = (
    "leds",
    "switches",
    "keys",
    "display",
    "video",
    "leds_green",
    *GENERAL_ROLES,
)
MEMORY_KEYS = ("sdram", "sram", "nor", "onchip_flash", "serial_flash")
ACTIVE_LEVELS = ("high", "low")
_IDCODE = re.compile(r"^[0-9A-Fa-f]{8}$")
_USB_ID = re.compile(r"^[0-9A-Fa-f]{4}:[0-9A-Fa-f]{4}$")


def _device(entry: Section) -> JtagDevice | None:
    """Lê um dispositivo da cadeia JTAG.

    Parameters
    ----------
    entry : Section
        O dispositivo.

    Returns
    -------
    JtagDevice or None
        O dispositivo; None quando é inválido.
    """
    name = entry.text("name")
    idcode = entry.text("idcode")
    fpga = entry.flag("fpga", required=False)
    hps = entry.flag("hps", required=False)
    confirmed = entry.text("confirmed", required=False, choices=CONFIRMATIONS)
    entry.done()
    if idcode is not None and not _IDCODE.match(idcode):
        entry.fail("idcode", "must be 8 hexadecimal digits")
    if fpga and hps:
        entry.fail("hps", "cannot be set on the FPGA")
    if name is None or idcode is None:
        return None
    return JtagDevice(name, idcode.upper(), fpga, hps, confirmed)


def _usb(jtag: Section) -> tuple[UsbId, ...]:
    """Lê os identificadores USB do cabo.

    Parameters
    ----------
    jtag : Section
        A seção `jtag`.

    Returns
    -------
    tuple of UsbId
        Os identificadores.
    """
    found: list[UsbId] = []
    for index, item in enumerate(jtag.items("usb", required=False)):
        entry = Section(f"{jtag.label}.usb[{index}]", item, jtag.problems)
        usb_id = entry.text("id")
        state = entry.text("state", required=False)
        confirmed = entry.text("confirmed", choices=CONFIRMATIONS)
        entry.done()
        if usb_id and not _USB_ID.match(usb_id):
            entry.fail("id", "must be vid:pid in hexadecimal")
        elif usb_id and confirmed:
            found.append(UsbId(usb_id, state or "", confirmed))
    return tuple(found)


def _jtag(top: Section) -> Jtag | None:
    """Lê a seção `jtag`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    Jtag or None
        O cabo e a cadeia; None quando a seção é inválida.
    """
    jtag = top.section("jtag")
    if jtag is None:
        return None
    cable = jtag.text("cable", choices=CABLES)
    cable_name = jtag.text("cable_name", required=False)
    usb = _usb(jtag)
    # O sketch do SAMD21 e os pads externos são descrições livres.
    jtag.section("samd21", required=False)
    jtag.section("external_pads", required=False)
    devices = [
        device
        for index, item in enumerate(jtag.items("chain"))
        if (
            device := _device(
                Section(f"{jtag.label}.chain[{index}]", item, top.problems)
            )
        )
        is not None
    ]
    jtag.done()
    if sum(1 for device in devices if device.fpga) != 1:
        jtag.fail("chain", "must name exactly one FPGA (fpga: true)")
    if cable is None:
        return None
    return Jtag(cable, cable_name, tuple(devices), usb)


def _capacity(
    parent: Section, key: str, kind_key: str, total_key: str
) -> Capacity:
    """Lê uma entrada de capacidade de `resources`.

    Parameters
    ----------
    parent : Section
        A seção `resources`.
    key : str
        A entrada (`logic`, `block_ram`, `multipliers`).
    kind_key : str
        O campo que nomeia a unidade ou o tipo (`unit` ou `kind`).
    total_key : str
        O campo que tem a quantidade.

    Returns
    -------
    Capacity
        A capacidade; um total desconhecido é None.
    """
    entry = parent.section(key)
    if entry is None:
        return Capacity("", None)
    kind = entry.text(kind_key)
    total = entry.integer(total_key, nullable=True, minimum=0)
    bits = None
    if key == "block_ram":
        bits = entry.integer("bits_per_block", minimum=1)
    entry.done()
    return Capacity(kind or "", total, bits)


def _resources(top: Section) -> Resources | None:
    """Lê a seção `resources`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    Resources or None
        As capacidades; None quando a seção falta.
    """
    res = top.section("resources")
    if res is None:
        return None
    logic = _capacity(res, "logic", "unit", "total")
    block = _capacity(res, "block_ram", "kind", "blocks")
    mult = _capacity(res, "multipliers", "kind", "total")
    plls = res.integer("plls", nullable=True, minimum=0)
    pins = res.integer("user_pins", required=False, nullable=True, minimum=0)
    res.done()
    return Resources(logic, block, mult, plls, pins)


def _clocks(top: Section) -> Clocks | None:
    """Lê a seção `clocks`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    Clocks or None
        Os clocks; None quando a seção é inválida.
    """
    clocks = top.section("clocks")
    if clocks is None:
        return None
    inputs: list[ClockInput] = []
    for index, item in enumerate(clocks.items("inputs")):
        entry = Section(f"{clocks.label}.inputs[{index}]", item, top.problems)
        name = entry.text("name")
        signal = entry.text("signal")
        mhz = entry.number("mhz", minimum=0)
        entry.done()
        if name and signal and mhz is not None:
            inputs.append(ClockInput(name, signal, mhz))
    reference = clocks.text("reference")
    reset = clocks.section("reset")
    signal = level = None
    if reset is not None:
        signal = reset.text("signal")
        level = reset.text("active", choices=ACTIVE_LEVELS)
        reset.done()
    clocks.done()
    if reference and reference not in {c.name for c in inputs}:
        clocks.fail("reference", f"names no input ({reference})")
    if reference is None or signal is None or level is None:
        return None
    return Clocks(tuple(inputs), reference, signal, level)


def role_section(io: Section, role: str) -> Section | None:
    """Abre a seção de um papel de E/S na forma com `signals`.

    Parameters
    ----------
    io : Section
        A seção `io`.
    role : str
        A chave sendo lida.

    Returns
    -------
    Section or None
        A seção do papel; None para um papel desconhecido (relatado) e
        para o vídeo, que tem campos próprios.
    """
    if role not in IO_ROLES:
        io.fail(role, f"is not a role ({', '.join(IO_ROLES)})")
        return None
    return None if role == "video" else io.section(role)


def _io_role(entry: Section, role: str) -> IoRole | None:
    """Lê um papel da seção `io`.

    Parameters
    ----------
    entry : Section
        A seção do papel.
    role : str
        O papel.

    Returns
    -------
    IoRole or None
        O papel; None, depois de relatar, quando não é válido. `signals`
        é um grupo ou uma lista de grupos (os pinos do papel são
        numerados na ordem da lista). `active` é obrigatório, exceto nos
        papéis de uso geral, que não têm polaridade.
        `bidirectional: true` (ou `direction: inout`) pede ao top portas
        `inout`.
    """
    groups = entry.one_or_more("signals")
    general = role in GENERAL_ROLES
    active = entry.text("active", required=not general, choices=ACTIVE_LEVELS)
    both = entry.flag("bidirectional", required=False)
    direction = entry.text("direction", required=False, choices=("inout",))
    entry.done()
    if not groups or not (active or general):
        return None
    return IoRole(
        groups[0],
        active or "high",
        groups if len(groups) > 1 else (),
        both or direction == "inout",
    )


def _io(top: Section) -> dict[str, IoRole]:
    """Lê a seção `io`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    dict of str to IoRole
        Os papéis que a placa tem.
    """
    io = top.section("io", required=False)
    roles: dict[str, IoRole] = {}
    if io is None:
        return roles
    for role in io.names():
        entry = role_section(io, role)
        if entry is None:
            continue
        found = _io_role(entry, role)
        if found is not None:
            roles[role] = found
    return roles


def _video(top: Section) -> VideoRole | None:
    """Lê a seção `io.video`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    VideoRole or None
        A saída de vídeo; None quando a placa não tem ou ela é inválida.
    """
    io = top.section("io", required=False)
    if io is None or "video" not in io.names():
        return None
    entry = io.section("video")
    return None if entry is None else parse_video_role(entry)


def _memory(key: str, entry: Section) -> MemoryDevice:
    """Lê uma entrada de `memories`.

    Parameters
    ----------
    key : str
        O tipo da memória.
    entry : Section
        A entrada.

    Returns
    -------
    MemoryDevice
        A memória.
    """
    if key == "onchip_flash":
        entry.text("kind")
        size = entry.integer("user_bytes", minimum=1)
        return MemoryDevice(bytes=size)
    if key == "serial_flash":
        chip = entry.text("chip", nullable=True)
        size = entry.integer("bytes", minimum=1)
        entry.flag("shared_with_config", required=False)
        return MemoryDevice(chip=chip, bytes=size)
    chip = entry.text("chip")
    signals = entry.one_or_more("signals")
    if key == "sdram":
        chips = entry.integer("chips", minimum=1) or 1
        phase = entry.integer("clk_phase_ps", nullable=True, minimum=0)
        return MemoryDevice(chip, chips, None, signals, phase)
    width = entry.integer("bus_width", minimum=1)
    return MemoryDevice(chip, 1, width, signals)


def _memories(top: Section) -> dict[str, MemoryDevice]:
    """Lê a seção `memories`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    dict of str to MemoryDevice
        As memórias que a placa carrega.
    """
    section = top.section("memories", required=False)
    found: dict[str, MemoryDevice] = {}
    if section is None:
        return found
    for key in section.names():
        if key not in MEMORY_KEYS:
            section.fail(key, f"is not a memory ({', '.join(MEMORY_KEYS)})")
            continue
        entry = section.section(key)
        if entry is not None:
            found[key] = _memory(key, entry)
            entry.done()
    return found


def _console(top: Section) -> Console:
    """Lê a seção `console`.

    Parameters
    ----------
    top : Section
        A placa.

    Returns
    -------
    Console
        O console padrão e a UART, vazia quando não há uma.
    """
    console = top.section("console", required=False)
    if console is None:
        return Console("jtag", ())
    default = console.text("default", required=False, choices=("jtag",))
    uart = console.section("uart", required=False)
    console.done()
    signals: tuple[str, ...] = ()
    if uart is not None:
        rx = uart.text("rx")
        tx = uart.text("tx")
        uart.done()
        signals = (rx, tx) if rx and tx else ()
    return Console(default or "jtag", signals)


def parse_board(raw: Any, label: str = "board") -> Board:
    """Lê um arquivo de placa, conferindo cada campo.

    Parameters
    ----------
    raw : Any
        O YAML lido.
    label : str, optional
        O nome usado nas mensagens.

    Returns
    -------
    Board
        A placa.

    Raises
    ------
    SchemaError
        Se um campo faltar, estiver escrito errado ou tiver o tipo
        errado.
    """
    problems: list[str] = []
    top = Section(label, raw, problems)
    # A ordem do literal é a ordem em que o arquivo é lido e relatado.
    values: dict[str, Any] = {
        "board": top.text("board"),
        "name": top.text("name"),
        "family": top.text("family"),
        "device": top.text("device"),
        "speed_grade": top.text("speed_grade"),
        "target_level": top.text(
            "target_level", required=False, choices=LEVELS
        ),
        "jtag": _jtag(top),
        "resources": _resources(top),
        "clocks": _clocks(top),
        "io": _io(top),
        "memories": _memories(top),
        "console": _console(top),
        "pins": top.text("pins"),
        "notes": tuple(top.texts("notes", required=False)),
        "video": _video(top),
        "buses": parse_buses(top),
        "connectors": parse_connectors(top),
    }
    top.done()
    raise_if(problems)
    return Board(
        BoardIdentity(
            values["board"],
            values["name"],
            values["family"],
            values["device"],
            values["speed_grade"],
            values["target_level"],
        ),
        values["jtag"],
        values["resources"],
        values["clocks"],
        BoardIo(
            values["io"],
            values["memories"],
            values["console"],
            values["video"],
            values["buses"],
            values["connectors"],
        ),
        BoardFiles(values["pins"], values["notes"]),
    )
