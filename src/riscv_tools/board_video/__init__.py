"""Resolve e confere a saída de vídeo de uma plataforma na placa."""

from riscv_tools.board_video.feasibility import (
    framebuffer_problem,
    pixel_clock_problem,
    window_problem,
)
from riscv_tools.board_video.pixel import (
    PixelRequest,
    pixel_request,
    uses_pixel,
)
from riscv_tools.board_video.plan import VideoPlan, plan_video
from riscv_tools.board_video.resolve import (
    VideoError,
    aspect_of,
    resolve_mode,
)

__all__ = [
    "PixelRequest",
    "VideoError",
    "VideoPlan",
    "aspect_of",
    "framebuffer_problem",
    "pixel_clock_problem",
    "pixel_request",
    "plan_video",
    "resolve_mode",
    "uses_pixel",
    "window_problem",
]
