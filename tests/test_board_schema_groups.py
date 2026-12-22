"""Testa que registros agrupados respondem pelos nomes planos."""

import dataclasses

from riscv_tools.board_schema import PlatformVideo
from riscv_tools.board_schema.delegate import Delegate
from riscv_tools.board_schema.model import (
    BlockRam,
    Family,
    FamilyFeatures,
    FamilyNames,
    PllSpec,
)


def _family() -> Family:
    """Monta uma família de valores conhecidos."""
    return Family(
        FamilyNames("cyclone-v", "Cyclone V", "alm"),
        PllSpec("altera_pll", (600.0, 1300.0), "pll", 18),
        BlockRam("m10k", 10240, "altsyncram"),
        FamilyFeatures(True, None, False, ("A",)),
        {"C7": 100.0},
        None,
    )


def test_a_family_answers_to_the_flat_names_of_its_groups() -> None:
    """Cada campo de um grupo é lido pelo registro que o contém."""
    family = _family()
    assert family.family == "cyclone-v"
    assert family.logic_unit == "alm"
    assert family.block_ram_kind == "m10k"
    assert family.block_ram_bits == 10240
    assert family.memory_ip == "altsyncram"
    assert family.virtual_jtag is True
    assert family.slew_rate is False
    assert family.qsf == ("A",)


def test_a_delegate_read_from_the_class_is_the_delegate() -> None:
    """O atributo vive na classe, não entre os campos."""
    assert isinstance(Family.__dict__["family"], Delegate)
    names = {field.name for field in dataclasses.fields(Family)}
    assert names == {
        "names",
        "pll",
        "ram",
        "features",
        "fmax_by_grade",
        "calibration",
    }


def test_a_video_request_built_from_flat_names_groups_them() -> None:
    """`PlatformVideo.of` põe cada nome plano no seu grupo."""
    request = PlatformVideo.of(
        width=640,
        fb_width=320,
        scale_y=(12, 5),
        v_back_porch=3,
        channel_bits=4,
        outside_manual=True,
    )
    assert request.mode.width == 640
    assert request.framebuffer.width == 320
    assert request.framebuffer.scale_y == (12, 5)
    assert request.porches.v_back == 3
    assert (request.width, request.fb_width, request.v_back_porch) == (
        640,
        320,
        3,
    )
    assert (request.channel_bits, request.outside_manual) == (4, True)
    assert PlatformVideo.of() == PlatformVideo()
