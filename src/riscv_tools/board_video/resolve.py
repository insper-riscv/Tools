"""Escolhe o modo de vídeo de uma plataforma numa placa.

A ordem é a do plano. Sem pedido, o modo é o `default_mode` da placa. Só
com uma proporção, é o maior modo dela que o manual da placa lista. Com
um tamanho, é o modo daquele tamanho no catálogo, com preferência pelos
modos que a placa lista.
"""

from math import gcd

from riscv_tools.board_schema import PlatformVideo, VideoMode, VideoRole


class VideoError(ValueError):
    """A placa não atende o pedido de vídeo."""


def aspect_of(width: int, height: int) -> str:
    """Escreve a proporção de um tamanho nos menores termos.

    Parameters
    ----------
    width : int
        As colunas.
    height : int
        As linhas.

    Returns
    -------
    str
        A proporção, como `4:3`, `16:9` ou `5:4`.
    """
    divisor = gcd(width, height)
    return f"{width // divisor}:{height // divisor}"


def _same_aspect(mode: VideoMode, aspect: str) -> bool:
    """Diz se um modo tem uma proporção.

    Parameters
    ----------
    mode : VideoMode
        O modo.
    aspect : str
        `4:3` ou `16:9`.

    Returns
    -------
    bool
        Verdadeiro quando a área visível tem essa proporção.
    """
    return aspect_of(mode.width, mode.height) == aspect


def _lookup(catalog: dict[str, VideoMode], name: str, owner: str) -> VideoMode:
    """Acha um modo do catálogo pelo nome.

    Parameters
    ----------
    catalog : dict of str to VideoMode
        O catálogo de modos.
    name : str
        O modo.
    owner : str
        Quem cita o modo, para a mensagem.

    Returns
    -------
    VideoMode
        O modo.

    Raises
    ------
    VideoError
        Se o catálogo não tem o modo.
    """
    if name not in catalog:
        known = ", ".join(catalog) or "none, video-modes.yaml is empty"
        raise VideoError(
            f"{owner} names mode {name}, which is not in video-modes.yaml "
            f"(known: {known})"
        )
    return catalog[name]


def _by_size(
    role: VideoRole,
    catalog: dict[str, VideoMode],
    request: PlatformVideo,
) -> VideoMode:
    """Acha o modo de um tamanho pedido.

    Parameters
    ----------
    role : VideoRole
        A saída de vídeo da placa.
    catalog : dict of str to VideoMode
        O catálogo de modos.
    request : PlatformVideo
        O pedido, com `width` e `height`.

    Returns
    -------
    VideoMode
        O modo. Entre várias taxas de atualização vale o padrão da placa,
        depois um modo que a placa lista e depois a menor taxa.

    Raises
    ------
    VideoError
        Se o catálogo não tem modo desse tamanho.
    """
    found = [
        mode
        for mode in catalog.values()
        if (mode.width, mode.height) == (request.width, request.height)
        and request.refresh_hz in (None, mode.refresh_hz)
    ]
    if not found:
        rate = "" if request.refresh_hz is None else f"@{request.refresh_hz}"
        sizes = ", ".join(sorted(catalog)) or "none"
        raise VideoError(
            f"io.video {request.width}x{request.height}{rate} is not in "
            f"video-modes.yaml (known: {sizes})"
        )
    return min(
        found,
        key=lambda m: (
            m.name != role.default_mode,
            m.name not in role.modes,
            m.refresh_hz,
        ),
    )


def _by_aspect(
    role: VideoRole,
    catalog: dict[str, VideoMode],
    request: PlatformVideo,
) -> VideoMode:
    """Acha o maior modo de uma proporção que a placa lista.

    Parameters
    ----------
    role : VideoRole
        A saída de vídeo da placa.
    catalog : dict of str to VideoMode
        O catálogo de modos.
    request : PlatformVideo
        O pedido, com `aspect`.

    Returns
    -------
    VideoMode
        O modo com mais pixels e, no empate, a menor taxa de atualização.

    Raises
    ------
    VideoError
        Se a placa não lista modo dessa proporção.
    """
    aspect = str(request.aspect)
    listed = [
        _lookup(catalog, name, "io.video.modes of the board")
        for name in role.modes
    ]
    found = [
        mode
        for mode in listed
        if _same_aspect(mode, aspect)
        and request.refresh_hz in (None, mode.refresh_hz)
    ]
    if not found:
        shown = ", ".join(
            f"{m.name} ({aspect_of(m.width, m.height)})" for m in listed
        )
        raise VideoError(
            f"io.video aspect {aspect} has no mode among the modes of the "
            f"board: {shown}"
        )
    return min(found, key=lambda m: (-m.width * m.height, m.refresh_hz))


def resolve_mode(
    role: VideoRole,
    catalog: dict[str, VideoMode],
    request: PlatformVideo,
) -> VideoMode:
    """Escolhe o modo de um pedido.

    Parameters
    ----------
    role : VideoRole
        A saída de vídeo da placa.
    catalog : dict of str to VideoMode
        O catálogo de modos.
    request : PlatformVideo
        O pedido da plataforma, vazio para o padrão da placa.

    Returns
    -------
    VideoMode
        O modo.

    Raises
    ------
    VideoError
        Se o modo não existe, a proporção não casa com o tamanho ou o
        pedido não permite escolher um modo.
    """
    sized = request.width is not None and request.height is not None
    if sized:
        mode = _by_size(role, catalog, request)
        if request.aspect and not _same_aspect(mode, request.aspect):
            raise VideoError(
                f"io.video {mode.width}x{mode.height} is "
                f"{aspect_of(mode.width, mode.height)}, not "
                f"{request.aspect}"
            )
        return mode
    if request.aspect:
        return _by_aspect(role, catalog, request)
    if request.refresh_hz is not None:
        raise VideoError(
            "io.video refresh_hz needs width and height or aspect"
        )
    return _lookup(catalog, role.default_mode, "default_mode of the board")
