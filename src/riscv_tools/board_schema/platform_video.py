"""Lê o pedido `io.video` de um `platform.yaml`."""

import re
from dataclasses import dataclass, field
from math import gcd
from typing import Any, TypedDict, Unpack, cast

from riscv_tools.board_schema.fields import Section, raise_if
from riscv_tools.board_schema.video import CHANNEL_BITS, read_aspect

# Nome do periférico de vídeo na lista `peripherals` da plataforma.
VIDEO_PERIPHERAL = "VIDEO"
# Formatos de pixel do periférico `video`: o indexado é o padrão.
PIXEL_FORMATS = ("indexed", "direct")
# Ampliação vertical racional `NUM/DEN`: o registrador de formato do
# periférico guarda o numerador em 4 bits e o denominador em 3.
RATIO = re.compile(r"(\d+)/(\d+)")
MAX_RATIO_NUM = 15
MAX_RATIO_DEN = 7


@dataclass(frozen=True)
class ModeRequest:
    """O tamanho e a taxa que escolhem um modo da placa.

    Parameters
    ----------
    width : int or None
        As colunas visíveis do modo.
    height : int or None
        As linhas visíveis do modo.
    aspect : str or None
        `4:3` ou `16:9`.
    refresh_hz : int or None
        A taxa de atualização, para distinguir dois modos de um mesmo
        tamanho.
    """

    width: int | None = None
    height: int | None = None
    aspect: str | None = None
    refresh_hz: int | None = None


@dataclass(frozen=True)
class FramebufferRequest:
    """O framebuffer que a plataforma pede.

    Parameters
    ----------
    width : int or None
        As colunas do framebuffer; as colunas visíveis quando None.
    height : int or None
        As linhas do framebuffer; as linhas visíveis quando None.
    pixel_format : str or None
        `indexed` (8 bits por pixel e uma paleta de 256 cores, o padrão)
        ou `direct` (a cor no pixel).
    scale : int or None
        A ampliação de cada pixel do framebuffer em x e em y; a maior
        que cabe na área visível quando None.
    scale_y : tuple of (int, int) or None
        A ampliação vertical racional `NUM/DEN` (como escrita em
        `scale_y: 12/5`), com `scale` como a horizontal. None mantém a
        ampliação inteira `scale` em y.
    """

    width: int | None = None
    height: int | None = None
    pixel_format: str | None = None
    scale: int | None = None
    scale_y: tuple[int, int] | None = None


@dataclass(frozen=True)
class PorchRequest:
    """Os porches que a plataforma pede, em pixels e em linhas.

    Parameters
    ----------
    h_front : int or None
        O front porch em pixels; None mantém o do modo. Quando escrito
        sozinho, o back porch fica com o que mantém o total.
    h_back : int or None
        O back porch em pixels, com a mesma regra.
    v_front : int or None
        O front porch em linhas, com a mesma regra.
    v_back : int or None
        O back porch em linhas, com a mesma regra.
    """

    h_front: int | None = None
    h_back: int | None = None
    v_front: int | None = None
    v_back: int | None = None


class VideoFields(TypedDict, total=False):
    """Os nomes planos que `PlatformVideo.of` recebe."""

    width: int | None
    height: int | None
    aspect: str | None
    refresh_hz: int | None
    channel_bits: int | None
    fb_width: int | None
    fb_height: int | None
    outside_manual: bool
    pixel_format: str | None
    scale: int | None
    scale_y: tuple[int, int] | None
    h_front_porch: int | None
    h_back_porch: int | None
    v_front_porch: int | None
    v_back_porch: int | None


@dataclass(frozen=True)
class PlatformVideo:
    """O que a plataforma pede da saída de vídeo.

    Todo campo é opcional, e um pedido sem campos usa o modo padrão da
    placa. `PlatformVideo.of` monta um a partir dos nomes planos de
    `io.video` (`width`, `height`, `aspect`, `refresh_hz`,
    `channel_bits`, `fb_width`, `fb_height`, `outside_manual`,
    `pixel_format`, `scale`, `scale_y`, `h_front_porch`, `h_back_porch`,
    `v_front_porch` e `v_back_porch`), e cada um deles também é um
    atributo somente leitura do pedido.

    Parameters
    ----------
    mode : ModeRequest
        O tamanho e a taxa do modo.
    framebuffer : FramebufferRequest
        O framebuffer.
    porches : PorchRequest
        Os porches.
    channel_bits : int or None
        Os bits de cada canal de cor; o valor da placa quando None.
    outside_manual : bool
        Se um modo que o manual da placa não lista pode ser usado.
    """

    mode: ModeRequest = field(default_factory=ModeRequest)
    framebuffer: FramebufferRequest = field(default_factory=FramebufferRequest)
    porches: PorchRequest = field(default_factory=PorchRequest)
    channel_bits: int | None = None
    outside_manual: bool = False

    @classmethod
    def of(cls, **given: Unpack[VideoFields]) -> PlatformVideo:
        """Monta um pedido a partir dos nomes planos de `io.video`.

        Parameters
        ----------
        **given : Unpack[VideoFields]
            Os campos escritos; cada um omitido é None (False para
            `outside_manual`).

        Returns
        -------
        PlatformVideo
            O pedido.
        """
        return cls(
            ModeRequest(
                given.get("width"),
                given.get("height"),
                given.get("aspect"),
                given.get("refresh_hz"),
            ),
            FramebufferRequest(
                given.get("fb_width"),
                given.get("fb_height"),
                given.get("pixel_format"),
                given.get("scale"),
                given.get("scale_y"),
            ),
            PorchRequest(
                given.get("h_front_porch"),
                given.get("h_back_porch"),
                given.get("v_front_porch"),
                given.get("v_back_porch"),
            ),
            given.get("channel_bits"),
            given.get("outside_manual", False),
        )

    @property
    def width(self) -> int | None:
        """As colunas visíveis do modo."""
        return self.mode.width

    @property
    def height(self) -> int | None:
        """As linhas visíveis do modo."""
        return self.mode.height

    @property
    def aspect(self) -> str | None:
        """A proporção do modo."""
        return self.mode.aspect

    @property
    def refresh_hz(self) -> int | None:
        """A taxa de atualização do modo."""
        return self.mode.refresh_hz

    @property
    def fb_width(self) -> int | None:
        """As colunas do framebuffer."""
        return self.framebuffer.width

    @property
    def fb_height(self) -> int | None:
        """As linhas do framebuffer."""
        return self.framebuffer.height

    @property
    def pixel_format(self) -> str | None:
        """O formato de pixel."""
        return self.framebuffer.pixel_format

    @property
    def scale(self) -> int | None:
        """A ampliação de cada pixel do framebuffer."""
        return self.framebuffer.scale

    @property
    def scale_y(self) -> tuple[int, int] | None:
        """A ampliação vertical racional."""
        return self.framebuffer.scale_y

    @property
    def h_front_porch(self) -> int | None:
        """O front porch horizontal."""
        return self.porches.h_front

    @property
    def h_back_porch(self) -> int | None:
        """O back porch horizontal."""
        return self.porches.h_back

    @property
    def v_front_porch(self) -> int | None:
        """O front porch vertical."""
        return self.porches.v_front

    @property
    def v_back_porch(self) -> int | None:
        """O back porch vertical."""
        return self.porches.v_back


def _ratio(entry: Section) -> tuple[int, int] | None:
    """Lê o campo `scale_y`, uma razão reduzida `NUM/DEN`.

    Parameters
    ----------
    entry : Section
        A seção.

    Returns
    -------
    tuple of (int, int) or None
        O numerador e o denominador; None quando ausente ou inválido.
    """
    text = entry.text("scale_y", required=False)
    if text is None:
        return None
    found = RATIO.fullmatch(text.strip())
    if found is None:
        entry.fail("scale_y", "must be written NUM/DEN, for example 12/5")
        return None
    num, den = int(found.group(1)), int(found.group(2))
    if not 1 <= den <= num <= MAX_RATIO_NUM or den > MAX_RATIO_DEN:
        entry.fail(
            "scale_y",
            f"must have 1 <= DEN <= NUM, NUM <= {MAX_RATIO_NUM} and "
            f"DEN <= {MAX_RATIO_DEN}",
        )
        return None
    if gcd(num, den) != 1:
        entry.fail("scale_y", "must be in lowest terms (12/5, not 24/10)")
        return None
    return num, den


def _requested(platform: dict[str, Any]) -> bool:
    """Diz se uma plataforma lista o periférico de vídeo.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    bool
        True quando `peripherals` tem uma entrada chamada `VIDEO`.
    """
    items = platform.get("peripherals")
    if not isinstance(items, list):
        return False
    return any(
        isinstance(item, dict)
        and cast("dict[str, Any]", item).get("name") == VIDEO_PERIPHERAL
        for item in cast("list[Any]", items)
    )


def _read(entry: Section) -> PlatformVideo:
    """Lê os campos de uma seção `io.video`.

    Parameters
    ----------
    entry : Section
        A seção.

    Returns
    -------
    PlatformVideo
        O pedido.
    """
    width = entry.integer("width", required=False, minimum=1)
    height = entry.integer("height", required=False, minimum=1)
    aspect = read_aspect(entry, "aspect")
    refresh = entry.integer("refresh_hz", required=False, minimum=1)
    bits = entry.integer("channel_bits", required=False)
    fb_width = entry.integer("fb_width", required=False, minimum=1)
    fb_height = entry.integer("fb_height", required=False, minimum=1)
    outside = entry.flag("outside_manual", required=False)
    pixel_format = entry.text(
        "pixel_format", required=False, choices=PIXEL_FORMATS
    )
    scale = entry.integer("scale", required=False, minimum=1)
    scale_y = _ratio(entry)
    porches = [
        entry.integer(f"{axis}_{kind}_porch", required=False, minimum=0)
        for axis in ("h", "v")
        for kind in ("front", "back")
    ]
    entry.done()
    if bits is not None and bits not in CHANNEL_BITS:
        entry.fail("channel_bits", "must be 4 or 8")
        bits = None
    if (width is None) != (height is None):
        entry.fail("width", "and height must be written together")
    if (fb_width is None) != (fb_height is None):
        entry.fail("fb_width", "and fb_height must be written together")
    return PlatformVideo.of(
        width=width,
        height=height,
        aspect=aspect,
        refresh_hz=refresh,
        channel_bits=bits,
        fb_width=fb_width,
        fb_height=fb_height,
        outside_manual=outside,
        pixel_format=pixel_format,
        scale=scale,
        scale_y=scale_y,
        h_front_porch=porches[0],
        h_back_porch=porches[1],
        v_front_porch=porches[2],
        v_back_porch=porches[3],
    )


def parse_platform_video(
    platform: dict[str, Any], section: Section | None, problems: list[str]
) -> PlatformVideo | None:
    """Lê o pedido de vídeo de uma plataforma.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.
    section : Section or None
        A seção `io`, None quando a plataforma não tem.
    problems : list of str
        Recebe os problemas achados.

    Returns
    -------
    PlatformVideo or None
        O pedido. Uma plataforma que escreve `io.video` (mesmo vazio) ou
        lista o periférico `VIDEO` pede vídeo; None quer dizer que ela
        não pede.
    """
    if section is None or "video" not in section.names():
        return PlatformVideo() if _requested(platform) else None
    entry = section.section("video", nullable=True)
    if entry is None:
        return PlatformVideo()
    count = len(problems)
    request = _read(entry)
    return request if len(problems) == count else PlatformVideo()


def read_platform_video(platform: dict[str, Any]) -> PlatformVideo | None:
    """Lê só o pedido de vídeo de uma plataforma.

    Parameters
    ----------
    platform : dict of str to Any
        A plataforma carregada.

    Returns
    -------
    PlatformVideo or None
        O pedido; None quando a plataforma não pede vídeo.

    Raises
    ------
    SchemaError
        Se um campo do pedido estiver escrito errado ou tiver o tipo
        errado.
    """
    problems: list[str] = []
    top = Section("platform", platform, problems)
    request = parse_platform_video(
        platform, top.section("io", required=False), problems
    )
    raise_if(problems)
    return request
