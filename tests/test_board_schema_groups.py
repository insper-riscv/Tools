"""Tests that grouped records answer to the flat names of a field."""

import dataclasses

from support import check, check_equal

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
    """Build a family of known values."""
    return Family(
        FamilyNames("cyclone-v", "Cyclone V", "alm"),
        PllSpec("altera_pll", (600.0, 1300.0), "pll", 18),
        BlockRam("m10k", 10240, "altsyncram"),
        FamilyFeatures(True, None, False, ("A",)),
        {"C7": 100.0},
        None,
    )


def test_a_family_answers_to_the_flat_names_of_its_groups() -> None:
    """Each field of a group reads through the record that holds it."""
    family = _family()
    check_equal(family.family, "cyclone-v")
    check_equal(family.logic_unit, "alm")
    check_equal(family.block_ram_kind, "m10k")
    check_equal(family.block_ram_bits, 10240)
    check_equal(family.memory_ip, "altsyncram")
    check_equal(family.virtual_jtag, True)
    check_equal(family.slew_rate, False)
    check_equal(family.qsf, ("A",))


def test_a_delegate_read_from_the_class_is_the_delegate() -> None:
    """The attribute lives in the class, not among the fields."""
    check(isinstance(Family.__dict__["family"], Delegate))
    names = {field.name for field in dataclasses.fields(Family)}
    check_equal(
        names,
        {"names", "pll", "ram", "features", "fmax_by_grade", "calibration"},
    )


def test_a_video_request_built_from_flat_names_groups_them() -> None:
    """`PlatformVideo.of` puts each flat name in its group."""
    request = PlatformVideo.of(
        width=640,
        fb_width=320,
        scale_y=(12, 5),
        v_back_porch=3,
        channel_bits=4,
        outside_manual=True,
    )
    check_equal(request.mode.width, 640)
    check_equal(request.framebuffer.width, 320)
    check_equal(request.framebuffer.scale_y, (12, 5))
    check_equal(request.porches.v_back, 3)
    check_equal(
        (request.width, request.fb_width, request.v_back_porch),
        (640, 320, 3),
    )
    check_equal((request.channel_bits, request.outside_manual), (4, True))
    check_equal(PlatformVideo.of(), PlatformVideo())
