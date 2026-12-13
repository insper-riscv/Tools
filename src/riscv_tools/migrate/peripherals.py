"""As regras dos periféricos.

Os da tabela (UART, CLINT, PLIC) e os temporizadores não usam pinos da
placa e vão como estão. Os externos usam uma cópia de um papel de
`buses`, ou a saída de vídeo: vão com os pinos padrão da placa nova.
"""

from typing import Any, cast

from riscv_tools import names
from riscv_tools.board_schema import BusInstance
from riscv_tools.memory_map import external, external_entry
from riscv_tools.memory_map.kinds import EXTERNAL, ExternalKind
from riscv_tools.migrate.context import Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.gpio import GROUP_KINDS, adapt_block
from riscv_tools.migrate.pending import Option, Pending, keep
from riscv_tools.new_project.offered import board_fields

VIDEO_ROLE = "video"
# Os campos que decorrem dos pinos de um papel da placa.
_PIN_FIELDS = ("chip", "three_wire", "mode", "has_flow_control")
Block = dict[str, Any]


def supports_pins() -> bool:
    """Diz se este Tools aceita `pins` num periférico externo."""
    block: Block = {"kind": "ir", "base": 0, "pins": {}}
    try:
        external_entry.entry("PROBE", block)
    except ValueError:
        return False
    return True


def remove(draft: Draft, name: str, reason: str) -> None:
    """Tira um periférico externo que a placa nova não atende.

    Parameters
    ----------
    draft : Draft
        O documento em montagem.
    name : str
        O periférico.
    reason : str
        O que falta na placa.
    """
    block = dict(cast("Block", draft.original["peripherals"][name]))
    options = [Option("remove", "leave it removed")]
    kind = EXTERNAL.get(str(block.get("kind")))
    if "pins" in block:
        reason += f" (it used the pins {block['pins']})"
    if supports_pins() and kind is not None and kind.role != VIDEO_ROLE:
        dropped = ("instance", "pins")
        free = {k: v for k, v in block.items() if k not in dropped}
        options.append(Option("wire", "wire it to free pins", None, free))
    draft.remove_peripheral(name)
    draft.add(
        Pending(
            "peripheral_missing",
            f"peripheral {name} ({block.get('kind')}): {reason}; it was "
            "removed from the new project. Code that uses it must change",
            ("peripherals", name),
            options=tuple(options),
        )
    )


def _copies(context: Context, kind: ExternalKind) -> list[BusInstance | None]:
    """Lista as cópias do papel na placa nova."""
    if kind.role == VIDEO_ROLE:
        video = context.board.video
        return [] if video is None or video.kind != "vga" else [None]
    return list(context.board.buses.get(kind.role, ()))


def _chosen_pins(context: Context, draft: Draft, name: str) -> None:
    """Troca os pinos escolhidos pela pessoa pelos padrão da placa."""
    chosen: Any = draft.value("peripherals", name, "pins")
    if chosen is None:
        return
    draft.delete("peripherals", name, "pins")
    draft.add(
        Pending(
            "peripheral_pins",
            f"peripheral {name} used pins chosen on board "
            f"{context.source.board} ({chosen}); the new project uses the "
            f"default pins of board {context.board.board}. Confirm or "
            "choose the pins",
            ("peripherals", name, "pins"),
            options=(keep("keep the default pins"),),
        )
    )


def _drop_variant_fields(draft: Draft, name: str, kind: ExternalKind) -> None:
    """Tira os campos que a variante nova da entidade não aceita."""
    block = cast("Block", draft.value("peripherals", name))
    variant = str(block.get(kind.variant_field, kind.default_variant))
    for field in kind.fields:
        if field.only and variant not in field.only:
            draft.delete("peripherals", name, names.spelled(block, field.name))


def _write_field(
    draft: Draft, name: str, field: str, value: Any
) -> str | None:
    """Escreve um campo que decorre dos pinos e diz o que mudou."""
    block = cast("Block", draft.value("peripherals", name))
    field = names.spelled(block, field)
    # Um controle de fluxo que o projeto não ligava fica desligado.
    if field.endswith("flow_control") and value and not block.get(field):
        return None
    if value is None and field in block:
        draft.delete("peripherals", name, field)
        return field
    if value is None or block.get(field) == value:
        return None
    draft.set(("peripherals", name, field), value)
    return f"{field}={value}"


def _follow_pins(
    context: Context, draft: Draft, name: str, bus: BusInstance
) -> None:
    """Escreve os campos que decorrem dos pinos da placa nova."""
    block = cast("Block", draft.value("peripherals", name))
    kind = EXTERNAL[str(block["kind"])]
    wanted = board_fields(kind.role, bus)
    written = [
        _write_field(draft, name, field, wanted.get(field))
        for field in _PIN_FIELDS
    ]
    changed = [item for item in written if item is not None]
    if not changed:
        return
    _drop_variant_fields(draft, name, kind)
    # Outro chip é outro driver, e a pessoa precisa saber.
    other_chip = kind.variant_field == "chip"
    draft.add(
        Pending(
            "peripheral_variant",
            f"peripheral {name} changed with the pins of board "
            f"{context.board.board}: {', '.join(changed)}",
            ("peripherals", name),
            "error" if other_chip else "warning",
            (keep("keep what the board wires"),),
            "variant",
        )
    )


def _lacking(context: Context, role: str, copies: int) -> str:
    """Diz o que falta de um papel na placa nova."""
    board = context.board.board
    if not copies:
        return f"board {board} has no {role}"
    return f"board {board} has only {copies} of {role}"


def _place(
    context: Context,
    draft: Draft,
    name: str,
    number: int,
) -> None:
    """Põe um periférico externo numa cópia do papel da placa nova."""
    block = cast("Block", draft.value("peripherals", name))
    kind = EXTERNAL[str(block["kind"])]
    copies = _copies(context, kind)
    if number >= len(copies):
        reason = _lacking(context, kind.role, len(copies))
        if block.get("need") != "optional":
            remove(draft, name, reason)
            return
        draft.add(
            Pending(
                "peripheral_omitted",
                f"peripheral {name} is optional and {reason}; the hardware "
                "leaves it out",
                ("peripherals", name),
                "warning",
                (keep("keep it"),),
            )
        )
        return
    _chosen_pins(context, draft, name)
    bus = copies[number]
    if bus is not None:
        _follow_pins(context, draft, name, bus)


def adapt(context: Context, draft: Draft, loaded: dict[str, Any]) -> None:
    """Leva os periféricos para a placa nova.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    loaded : dict of {str: Any}
        A plataforma original carregada, que diz a cópia do papel que
        cada periférico externo usa.
    """
    numbers = external.instances(loaded)
    listed: Any = draft.original.get("peripherals") or {}
    for name, raw in cast("dict[str, Block]", listed).items():
        kind = str(raw.get("kind"))
        if kind in GROUP_KINDS:
            adapt_block(context, draft, name, raw)
        elif kind in EXTERNAL:
            _place(context, draft, name, numbers[name])
