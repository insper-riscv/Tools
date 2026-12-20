"""O vídeo resolvido de uma plataforma na placa, pronto para o topo."""

from dataclasses import dataclass, replace
from typing import ClassVar, cast

from riscv_tools.board_schema import (
    PlatformVideo,
    VideoAxis,
    VideoMode,
    VideoRole,
)
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_video.resolve import VideoError, resolve_mode

# Uma cor tem três canais.
CHANNELS = 3
# Formato indexado: um byte por pixel e uma paleta de 256 entradas.
INDEXED = "indexed"
DIRECT = "direct"
INDEXED_BITS = 8
PALETTE_ENTRIES = 256
# A memória do framebuffer é escrita em palavras de 32 bits.
WORD_BITS = 32
HALF_WORD_BITS = 16


@dataclass(frozen=True)
class FramebufferPlan:
    """O framebuffer do vídeo resolvido.

    Parameters
    ----------
    width : int
        As colunas do framebuffer.
    height : int
        As linhas do framebuffer.
    pixel_format : str
        `indexed` (um byte que indexa a paleta) ou `direct` (a cor no
        pixel).
    scale : int
        A ampliação de cada pixel do framebuffer em x (e em y quando
        `scale_y` é None).
    scale_y : tuple of (int, int) or None
        A ampliação vertical racional `NUM/DEN` (12/5 leva 200 linhas a
        480), ou None quando y usa o `scale` inteiro.
    """

    width: int
    height: int
    pixel_format: str = INDEXED
    scale: int = 1
    scale_y: tuple[int, int] | None = None


@dataclass(frozen=True)
class VideoPlan:
    """O vídeo com que o topo gerado é construído.

    Todo campo de `framebuffer` também é um atributo só de leitura do
    plano (`plan.fb_width` lê `plan.framebuffer.width`).

    Parameters
    ----------
    kind : str
        `vga` ou `hdmi`.
    mode : VideoMode
        O modo resolvido.
    channel_bits : int
        Os bits de cada canal de cor.
    framebuffer : FramebufferPlan
        O tamanho, o formato de pixel e a ampliação do framebuffer.
    warnings : tuple of str
        Os avisos achados ao resolver.
    """

    kind: str
    mode: VideoMode
    channel_bits: int
    framebuffer: FramebufferPlan
    warnings: tuple[str, ...] = ()

    fb_width: ClassVar[Delegate[int]] = Delegate("framebuffer", "width")
    fb_height: ClassVar[Delegate[int]] = Delegate("framebuffer", "height")
    pixel_format: ClassVar[Delegate[str]] = Delegate("framebuffer")
    scale: ClassVar[Delegate[int]] = Delegate("framebuffer")
    scale_y: ClassVar[Delegate[tuple[int, int] | None]] = Delegate(
        "framebuffer"
    )

    @property
    def indexed(self) -> bool:
        """Diz se o pixel é um índice da paleta."""
        return self.pixel_format == INDEXED

    @property
    def pixel_bits(self) -> int:
        """Dá os bits que um pixel do framebuffer guarda.

        Returns
        -------
        int
            8 quando indexado; quando direto, 16 se os três canais cabem
            em 16 bits, senão 32 (o armazenamento da entidade `video`).
        """
        if self.indexed:
            return INDEXED_BITS
        narrow = CHANNELS * self.channel_bits <= HALF_WORD_BITS
        return HALF_WORD_BITS if narrow else WORD_BITS

    @property
    def row_words(self) -> int:
        """Dá as palavras de 32 bits de uma linha do framebuffer."""
        return -(-self.fb_width * self.pixel_bits // WORD_BITS)

    @property
    def framebuffer_words(self) -> int:
        """Dá as palavras de 32 bits do framebuffer inteiro."""
        return self.row_words * self.fb_height

    @property
    def framebuffer_bits(self) -> int:
        """Dá os bits do framebuffer inteiro."""
        return self.framebuffer_words * WORD_BITS

    @property
    def palette_bits(self) -> int:
        """Dá os bits da paleta (zero quando direto)."""
        if not self.indexed:
            return 0
        return PALETTE_ENTRIES * CHANNELS * self.channel_bits

    @property
    def memory_bits(self) -> int:
        """Dá os bits de memória do framebuffer e da paleta."""
        return self.framebuffer_bits + self.palette_bits

    def entity_generics(self) -> list[str]:
        """Escreve os generics da entidade `video` do Peripherals.

        Returns
        -------
        list of str
            Um `name => value` por generic que a entidade tem, com o
            framebuffer, o canal, o formato, a escala e o timing de cada
            eixo.
        """
        out = [
            f"fb_width => {self.fb_width}",
            f"fb_height => {self.fb_height}",
            f"channel_bits => {self.channel_bits}",
            f'pixel_format => "{self.pixel_format}"',
            f"scale => {self.scale}",
        ]
        if self.scale_y is not None:
            out += [
                f"v_scale_num => {self.scale_y[0]}",
                f"v_scale_den => {self.scale_y[1]}",
            ]
        for prefix, axis in (
            ("h", self.mode.horizontal),
            ("v", self.mode.vertical),
        ):
            out += [
                f"{prefix}_visible => {axis.visible}",
                f"{prefix}_front_porch => {axis.front_porch}",
                f"{prefix}_sync => {axis.sync}",
                f"{prefix}_back_porch => {axis.back_porch}",
                f"{prefix}_sync_positive => {str(axis.positive).lower()}",
            ]
        return out

    def generics(self) -> list[str]:
        """Escreve os generics do vídeo como associações VHDL.

        Returns
        -------
        list of str
            Um `name => value` por generic, com o tipo, os bits do canal,
            o tamanho e o formato do framebuffer, a escala e, para cada
            eixo (`h` e `v`), a área visível, os porches, o sincronismo,
            o total e a polaridade.
        """
        out = [
            f'video_kind => "{self.kind}"',
            f"video_channel_bits => {self.channel_bits}",
            f"video_fb_width => {self.fb_width}",
            f"video_fb_height => {self.fb_height}",
            f'video_pixel_format => "{self.pixel_format}"',
            f"video_scale => {self.scale}",
        ]
        if self.scale_y is not None:
            out += [
                f"video_v_scale_num => {self.scale_y[0]}",
                f"video_v_scale_den => {self.scale_y[1]}",
            ]
        for prefix, axis in (
            ("h", self.mode.horizontal),
            ("v", self.mode.vertical),
        ):
            out += [
                f"video_{prefix}_visible => {axis.visible}",
                f"video_{prefix}_front_porch => {axis.front_porch}",
                f"video_{prefix}_sync => {axis.sync}",
                f"video_{prefix}_back_porch => {axis.back_porch}",
                f"video_{prefix}_total => {axis.total}",
                f"video_{prefix}_sync_positive => "
                f"{str(axis.positive).lower()}",
            ]
        return out


def _porches(
    axis: VideoAxis, front: int | None, back: int | None, label: str
) -> VideoAxis:
    """Aplica a um eixo os porches que a plataforma escreveu.

    Parameters
    ----------
    axis : VideoAxis
        O eixo do modo resolvido.
    front : int or None
        O front porch pedido, None para manter o do modo.
    back : int or None
        O back porch pedido, None para manter o do modo.
    label : str
        O prefixo do eixo (`h` ou `v`), para a mensagem.

    Returns
    -------
    VideoAxis
        O eixo com os porches. O que não foi escrito fica com o que
        mantém o total do modo.

    Raises
    ------
    VideoError
        Se a área visível, os porches e o sincronismo não somam o total
        do modo.
    """
    if front is None and back is None:
        return axis
    blank = axis.total - axis.visible - axis.sync
    if front is None:
        front = blank - cast(int, back)
    elif back is None:
        back = blank - front
    if front + cast(int, back) != blank or front < 0 or cast(int, back) < 0:
        raise VideoError(
            f"io.video {label}_front_porch {front} and {label}_back_porch "
            f"{back} must add up to {blank} (total {axis.total} minus "
            f"visible {axis.visible} and sync {axis.sync})"
        )
    return replace(axis, front_porch=front, back_porch=cast(int, back))


def _with_porches(mode: VideoMode, request: PlatformVideo) -> VideoMode:
    """Aplica ao modo resolvido os porches do pedido.

    Parameters
    ----------
    mode : VideoMode
        O modo resolvido.
    request : PlatformVideo
        O pedido.

    Returns
    -------
    VideoMode
        O modo com os porches pedidos, o mesmo quando não há nenhum.
    """
    return replace(
        mode,
        horizontal=_porches(
            mode.horizontal, request.h_front_porch, request.h_back_porch, "h"
        ),
        vertical=_porches(
            mode.vertical, request.v_front_porch, request.v_back_porch, "v"
        ),
    )


def _size(plan_mode: VideoMode, request: PlatformVideo) -> tuple[int, int]:
    """Escolhe o tamanho do framebuffer.

    Parameters
    ----------
    plan_mode : VideoMode
        O modo resolvido.
    request : PlatformVideo
        O pedido.

    Returns
    -------
    tuple of (int, int)
        As colunas e linhas, a área visível quando não pedidas.

    Raises
    ------
    VideoError
        Se o framebuffer é maior que a área visível.
    """
    width = request.fb_width or plan_mode.width
    height = request.fb_height or plan_mode.height
    if width > plan_mode.width or height > plan_mode.height:
        raise VideoError(
            f"io.video framebuffer {width}x{height} is larger than the "
            f"visible area {plan_mode.width}x{plan_mode.height} of mode "
            f"{plan_mode.name}"
        )
    return width, height


def plan_video(
    role: VideoRole,
    catalog: dict[str, VideoMode],
    request: PlatformVideo,
) -> VideoPlan:
    """Resolve o vídeo de uma plataforma numa placa.

    Parameters
    ----------
    role : VideoRole
        A saída de vídeo da placa.
    catalog : dict of str to VideoMode
        O catálogo de modos.
    request : PlatformVideo
        O pedido da plataforma.

    Returns
    -------
    VideoPlan
        O modo, a largura do canal e o framebuffer.

    Raises
    ------
    VideoError
        Se o modo falta no catálogo, está fora do manual da placa sem
        `outside_manual`, não casa com a proporção ou pede mais bits por
        canal que a placa.
    """
    mode = resolve_mode(role, catalog, request)
    warnings: list[str] = []
    if mode.name not in role.modes:
        if not request.outside_manual:
            raise VideoError(
                f"io.video mode {mode.name} is not in the modes of the "
                f"board ({', '.join(role.modes)}); write "
                f"outside_manual: true to use it anyway"
            )
        warnings.append(
            f"W io.video mode {mode.name} is outside the manual of the "
            f"board; the monitor may not accept it"
        )
    bits = request.channel_bits or role.channel_bits
    if bits > role.channel_bits:
        raise VideoError(
            f"io.video channel_bits {bits} exceeds the "
            f"{role.channel_bits} bits per channel of the board"
        )
    mode = _with_porches(mode, request)
    width, height = _size(mode, request)
    scale = _scale(mode, request, width, height)
    return VideoPlan(
        role.kind,
        mode,
        bits,
        FramebufferPlan(
            width,
            height,
            request.pixel_format or INDEXED,
            scale,
            request.scale_y,
        ),
        tuple(warnings),
    )


def _scale(
    mode: VideoMode, request: PlatformVideo, width: int, height: int
) -> int:
    """Escolhe a ampliação de cada pixel do framebuffer.

    Parameters
    ----------
    mode : VideoMode
        O modo resolvido.
    request : PlatformVideo
        O pedido.
    width : int
        As colunas do framebuffer.
    height : int
        As linhas do framebuffer.

    Returns
    -------
    int
        A escala pedida, ou a maior que cabe na área visível.

    Raises
    ------
    VideoError
        Se a imagem ampliada é maior que a área visível.
    """
    if request.scale_y is not None:
        return _scale_x(mode, request, width, height)
    fit = min(mode.width // width, mode.height // height)
    if request.scale is None:
        return max(fit, 1)
    if request.scale > fit:
        raise VideoError(
            f"io.video scale {request.scale} makes the {width}x{height} "
            f"framebuffer larger than the visible area {mode.width}x"
            f"{mode.height} of mode {mode.name}"
        )
    return request.scale


def _scale_x(
    mode: VideoMode, request: PlatformVideo, width: int, height: int
) -> int:
    """Escolhe a ampliação horizontal para uma vertical racional.

    Parameters
    ----------
    mode : VideoMode
        O modo resolvido.
    request : PlatformVideo
        O pedido, com `scale_y` definido.
    width : int
        As colunas do framebuffer.
    height : int
        As linhas do framebuffer.

    Returns
    -------
    int
        A escala pedida, ou a maior que cabe nas colunas.

    Raises
    ------
    VideoError
        Se a imagem ampliada é maior que a área visível.
    """
    num, den = cast("tuple[int, int]", request.scale_y)
    lines = -(-height * num // den)
    fit = mode.width // width
    scale = fit if request.scale is None else request.scale
    if scale > fit or lines > mode.height:
        raise VideoError(
            f"io.video scale {scale} and scale_y {num}/{den} make the "
            f"{width}x{height} framebuffer {width * scale}x{lines}, larger "
            f"than the visible area {mode.width}x{mode.height} of mode "
            f"{mode.name}"
        )
    return max(scale, 1)
