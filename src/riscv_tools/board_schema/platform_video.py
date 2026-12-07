"""Read the `io.video` request of a `platform.yaml`."""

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
    """The size and the rate that pick a mode of the board.

    Parameters
    ----------
    width : int or None
        The visible columns of the mode.
    height : int or None
        The visible lines of the mode.
    aspect : str or None
        `4:3` or `16:9`.
    refresh_hz : int or None
        The refresh rate, to tell two modes of one size apart.
    """

    width: int | None = None
    height: int | None = None
    aspect: str | None = None
    refresh_hz: int | None = None


@dataclass(frozen=True)
class FramebufferRequest:
    """The framebuffer the platform asks for.

    Parameters
    ----------
    width : int or None
        The columns of the framebuffer; the visible columns when None.
    height : int or None
        The lines of the framebuffer; the visible lines when None.
    pixel_format : str or None
        `indexed` (8 bits per pixel and a palette of 256 colors, the
        default) or `direct` (the color in the pixel).
    scale : int or None
        The enlargement of each framebuffer pixel in x and in y; the
        largest that fits the visible area when None.
    scale_y : tuple of (int, int) or None
        The rational vertical enlargement `NUM/DEN` (as written in
        `scale_y: 12/5`), with `scale` as the horizontal one; None keeps
        the integer enlargement `scale` in y.
    """

    width: int | None = None
    height: int | None = None
    pixel_format: str | None = None
    scale: int | None = None
    scale_y: tuple[int, int] | None = None


@dataclass(frozen=True)
class PorchRequest:
    """The porches the platform asks for, in pixels and in lines.

    Parameters
    ----------
    h_front : int or None
        The front porch in pixels; None keeps that of the mode. Written
        alone, the back porch takes what keeps the total.
    h_back : int or None
        The back porch in pixels, with the same rule.
    v_front : int or None
        The front porch in lines, with the same rule.
    v_back : int or None
        The back porch in lines, with the same rule.
    """

    h_front: int | None = None
    h_back: int | None = None
    v_front: int | None = None
    v_back: int | None = None


class VideoFields(TypedDict, total=False):
    """The flat names `PlatformVideo.of` takes."""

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
    """What the platform asks of the video output.

    Every field is optional, and a request with no field takes the
    default mode of the board. `PlatformVideo.of` builds one from the
    flat names of `io.video` (`width`, `height`, `aspect`, `refresh_hz`,
    `channel_bits`, `fb_width`, `fb_height`, `outside_manual`,
    `pixel_format`, `scale`, `scale_y`, `h_front_porch`, `h_back_porch`,
    `v_front_porch` and `v_back_porch`), and each of them is also a
    read-only attribute of the request.

    Parameters
    ----------
    mode : ModeRequest
        The size and the rate of the mode.
    framebuffer : FramebufferRequest
        The framebuffer.
    porches : PorchRequest
        The porches.
    channel_bits : int or None
        The bits of each color channel; the board value when None.
    outside_manual : bool
        Whether a mode that the manual of the board does not list may be
        used.
    """

    mode: ModeRequest = field(default_factory=ModeRequest)
    framebuffer: FramebufferRequest = field(default_factory=FramebufferRequest)
    porches: PorchRequest = field(default_factory=PorchRequest)
    channel_bits: int | None = None
    outside_manual: bool = False

    @classmethod
    def of(cls, **given: Unpack[VideoFields]) -> PlatformVideo:
        """Build a request from the flat names of `io.video`.

        Parameters
        ----------
        **given : Unpack[VideoFields]
            The fields written; each one left out is None (False for
            `outside_manual`).

        Returns
        -------
        PlatformVideo
            The request.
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
        """The visible columns of the mode."""
        return self.mode.width

    @property
    def height(self) -> int | None:
        """The visible lines of the mode."""
        return self.mode.height

    @property
    def aspect(self) -> str | None:
        """The aspect of the mode."""
        return self.mode.aspect

    @property
    def refresh_hz(self) -> int | None:
        """The refresh rate of the mode."""
        return self.mode.refresh_hz

    @property
    def fb_width(self) -> int | None:
        """The columns of the framebuffer."""
        return self.framebuffer.width

    @property
    def fb_height(self) -> int | None:
        """The lines of the framebuffer."""
        return self.framebuffer.height

    @property
    def pixel_format(self) -> str | None:
        """The pixel format."""
        return self.framebuffer.pixel_format

    @property
    def scale(self) -> int | None:
        """The enlargement of each framebuffer pixel."""
        return self.framebuffer.scale

    @property
    def scale_y(self) -> tuple[int, int] | None:
        """The rational vertical enlargement."""
        return self.framebuffer.scale_y

    @property
    def h_front_porch(self) -> int | None:
        """The horizontal front porch."""
        return self.porches.h_front

    @property
    def h_back_porch(self) -> int | None:
        """The horizontal back porch."""
        return self.porches.h_back

    @property
    def v_front_porch(self) -> int | None:
        """The vertical front porch."""
        return self.porches.v_front

    @property
    def v_back_porch(self) -> int | None:
        """The vertical back porch."""
        return self.porches.v_back


def _ratio(entry: Section) -> tuple[int, int] | None:
    """Read the `scale_y` field, a reduced ratio `NUM/DEN`.

    Parameters
    ----------
    entry : Section
        The section.

    Returns
    -------
    tuple of (int, int) or None
        The numerator and denominator; None when absent or invalid.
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
    """Tell whether a platform lists the video peripheral.

    Parameters
    ----------
    platform : dict of str to Any
        The loaded platform.

    Returns
    -------
    bool
        True when `peripherals` has an entry named `VIDEO`.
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
    """Read the fields of an `io.video` section.

    Parameters
    ----------
    entry : Section
        The section.

    Returns
    -------
    PlatformVideo
        The request.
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
    """Read the video request of a platform.

    Parameters
    ----------
    platform : dict of str to Any
        The loaded platform.
    section : Section or None
        The `io` section, None when the platform has none.
    problems : list of str
        Receives the problems found.

    Returns
    -------
    PlatformVideo or None
        The request. A platform that writes `io.video` (even empty) or
        lists the `VIDEO` peripheral asks for video; None means it asks
        for none.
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
    """Read only the video request of a platform.

    Parameters
    ----------
    platform : dict of str to Any
        The loaded platform.

    Returns
    -------
    PlatformVideo or None
        The request; None when the platform asks for no video.

    Raises
    ------
    SchemaError
        If a field of the request is misspelled or of the wrong type.
    """
    problems: list[str] = []
    top = Section("platform", platform, problems)
    request = parse_platform_video(
        platform, top.section("io", required=False), problems
    )
    raise_if(problems)
    return request
