"""As regras do vídeo e dos papéis de E/S pedidos em `io`."""

from typing import Any, cast

from riscv_tools.board_schema import (
    SchemaError,
    VideoRole,
    read_platform_video,
    role_count,
)
from riscv_tools.board_video import VideoError, resolve_mode
from riscv_tools.migrate.context import Context
from riscv_tools.migrate.draft import Draft
from riscv_tools.migrate.pending import Option, Pending, keep, setting

_PATH = ("io", "video")
# O que escolhe o modo, e o que só vale para o modo com que foi escrito.
_CHOICE = ("width", "height", "aspect", "refresh_hz")
_PORCHES = tuple(
    f"{axis}_{kind}_porch" for axis in ("h", "v") for kind in ("front", "back")
)


def _video(draft: Draft) -> dict[str, Any]:
    """Lê `io.video`, vazio quando não há."""
    found: Any = draft.value(*_PATH)
    return cast("dict[str, Any]", found) if isinstance(found, dict) else {}


def _listed(context: Context, draft: Draft, role: VideoRole) -> bool:
    """Diz se a placa nova lista o modo pedido."""
    modes = context.catalog.load_video_modes()
    try:
        request = read_platform_video(draft.current)
        if request is None or request.outside_manual:
            return True
        return resolve_mode(role, modes, request).name in role.modes
    except SchemaError:
        # A conferência da plataforma diz o que está errado no pedido.
        return True
    except VideoError:
        return False


def _choice(context: Context, name: str) -> Option:
    """Dá a opção de usar um modo da placa nova."""
    mode = context.catalog.load_video_modes()[name]
    values = (mode.width, mode.height, None, mode.refresh_hz)
    changes = tuple(
        setting((*_PATH, field), value)
        for field, value in zip(_CHOICE, values, strict=True)
        if value is not None
    )
    return Option(name, f"use {name}", changes)


def _mode(context: Context, draft: Draft, role: VideoRole) -> None:
    """Troca um modo que a placa nova não lista."""
    request = _video(draft)
    if _listed(context, draft, role):
        return
    asked = {k: request[k] for k in _CHOICE if k in request}
    for field in (*_CHOICE, *_PORCHES):
        draft.delete(*_PATH, field)
    others = tuple(
        _choice(context, name)
        for name in role.modes
        if name != role.default_mode
    )
    draft.add(
        Pending(
            "video_mode",
            f"board {context.board.board} does not list the video mode "
            f"asked ({asked}); the new project uses {role.default_mode}",
            (*_PATH, "width"),
            options=(keep(f"keep {role.default_mode}"), *others),
        )
    )


def _bits(context: Context, draft: Draft, role: VideoRole) -> None:
    """Tira os bits por canal que a placa nova não liga."""
    bits = _video(draft).get("channel_bits")
    if bits is None or int(bits) <= role.channel_bits:
        return
    draft.delete(*_PATH, "channel_bits")
    draft.add(
        Pending(
            "video_bits",
            f"the video had {bits} bits per channel and board "
            f"{context.board.board} wires {role.channel_bits}",
            (*_PATH, "channel_bits"),
            "warning",
            (keep(f"use {role.channel_bits} bits"),),
        )
    )


def _output(context: Context, draft: Draft) -> None:
    """Leva o pedido de vídeo."""
    role = context.board.video
    if role is not None:
        _mode(context, draft, role)
        _bits(context, draft, role)
        return
    if draft.value(*_PATH) is None and "video" not in (
        draft.value("io") or {}
    ):
        return
    draft.delete(*_PATH)
    # O periférico de vídeo que saiu já tem a pendência dele.
    if any(
        draft.original["peripherals"][name].get("kind") == "video"
        for name in draft.removed
    ):
        return
    draft.add(
        Pending(
            "video_missing",
            f"board {context.board.board} has no video output; the video "
            "request was removed",
            _PATH,
            options=(Option("remove", "leave it removed"),),
        )
    )


def _role(context: Context, draft: Draft, name: str) -> None:
    """Confere um papel de E/S pedido ao SoC."""
    need: Any = draft.value("io", name)
    count = int(cast("dict[str, Any]", need or {}).get("count", 0))
    role = context.board.io.get(name)
    has = 0 if role is None else role_count(role)
    if has >= count:
        return
    draft.delete("io", name)
    required = cast("dict[str, Any]", need).get("need") == "required"
    draft.add(
        Pending(
            "io_missing",
            f"the project asks for {count} of {name} and board "
            f"{context.board.board} has {has}; the request was removed",
            ("io", name),
            "error" if required else "warning",
            (Option("remove", "leave it removed"),),
        )
    )


def adapt(context: Context, draft: Draft) -> None:
    """Leva o vídeo e os papéis de `io`.

    Parameters
    ----------
    context : Context
        As placas.
    draft : Draft
        O documento em montagem.
    """
    listed: Any = draft.value("io")
    names = list(cast("dict[str, Any]", listed or {}))
    _output(context, draft)
    for name in names:
        if name != "video":
            _role(context, draft, name)
