"""Tests of the fields of the external kinds and their generics."""

import re
from fractions import Fraction
from typing import Any

import pytest
from support import check, check_equal, check_in

from riscv_tools.board_clocks import ClockPlan
from riscv_tools.memory_map import kinds
from riscv_tools.memory_map.external_entry import entry
from riscv_tools.top_generator.external import instance_generics
from riscv_tools.top_generator.spec import TopSpec

HDMI: dict[str, Any] = {
    "kind": "hdmi",
    "base": 0x80200000,
    "fb_width": 640,
    "fb_height": 360,
    "pixel_format": "direct",
    "scale": 2,
    "h_visible": 1280,
    "h_front_porch": 110,
    "h_sync": 40,
    "h_back_porch": 220,
    "h_sync_positive": True,
    "v_visible": 720,
    "v_front_porch": 5,
    "v_sync": 5,
    "v_back_porch": 20,
    "v_sync_positive": False,
    "mode_id": 4,
    "pixel_clock_khz": 74250,
    "opt_init": True,
    "init_auto_start": False,
    "init_table": "98030198",
    "audio_init_table": "0a00",
    "i2c_dev_addr": 57,
    "scl_hz": 400000,
    "int_active_low": False,
}


def _spec() -> TopSpec:
    """Make a top with the 50 MHz fallback clock and no pins."""
    plan = ClockPlan("CLOCK_50", Fraction(50), ())
    return TopSpec({}, plan, (), "pll", "top", {})


def _generics(item: dict[str, Any]) -> list[str]:
    """Give the generic map the top writes for one entry."""
    done = entry("X", item)
    kind = kinds.EXTERNAL[str(item["kind"])]
    variant = kind.variant(done)
    if variant is None:
        pytest.fail("the kind has no entity")
    return instance_generics(_spec(), done, variant, kind)


def test_hdmi_fields_become_the_generics_of_the_transmitter() -> None:
    """Each field of the `hdmi` kind is the generic of `hdmi_tx`."""
    found = _generics(HDMI)
    for text in (
        "clock_hz => 50000000",
        "fb_width => 640",
        "fb_height => 360",
        'pixel_format => "direct"',
        "scale => 2",
        "h_visible => 1280",
        "h_sync_positive => true",
        "v_sync_positive => false",
        "mode_id => 4",
        "pixel_clock_khz => 74250",
        "opt_init => true",
        "init_auto_start => false",
        'init_table => "98030198"',
        'audio_init_table => "0a00"',
        'i2c_dev_addr => "0111001"',
        "scl_hz => 400000",
        "int_active_low => false",
    ):
        check_in(text, found)
    check_equal(len(found), len(HDMI) - 1)


def test_only_the_fields_written_become_generics() -> None:
    """An entry without fields leaves every default to the entity."""
    check_equal(
        _generics({"kind": "hdmi", "base": 0}), ["clock_hz => 50000000"]
    )


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"pixel_format": "rgb"}, "must be one of ['indexed', 'direct']"),
        ({"init_table": "98zz"}, "must be hexadecimal"),
        ({"init_table": "980"}, "must be hexadecimal"),
        ({"i2c_dev_addr": 128}, "from 0 to 127"),
        ({"scale": 0}, "must be at least 1"),
        ({"fb_width": "320"}, "must be of type int"),
        ({"opt_init": 1}, "must be of type bool"),
        ({"h_front_porch": -1}, "must be at least 0"),
    ],
)
def test_a_hdmi_field_with_a_bad_value_is_refused(
    changes: dict[str, Any], message: str
) -> None:
    """The type, the choices and the limits are checked on reading."""
    with pytest.raises(ValueError, match=re.escape(message)):
        entry("X", {"kind": "hdmi", "base": 0, **changes})


@pytest.mark.parametrize(
    ("item", "message"),
    [
        (
            {"kind": "ps2", "device": "mouse", "rx_fifo_depth": 8},
            "does not apply to device mouse",
        ),
        (
            {"kind": "ps2", "device": "keyboard", "packet_timeout_cycles": 9},
            "does not apply to device keyboard",
        ),
        (
            {"kind": "adc", "chip": "ltc2308", "scan_hz": 10},
            "does not apply to chip ltc2308",
        ),
        (
            {"kind": "adc", "chip": "max10", "sclk_hz": 10},
            "does not apply to chip max10",
        ),
        (
            {"kind": "adc", "chip": "ltc2308", "channel_latency": 2},
            "must be at most 1",
        ),
        ({"kind": "usb", "setup_cycles": 256}, "must be at most 255"),
        ({"kind": "spi", "word_width": 33}, "must be at most 32"),
    ],
)
def test_a_field_of_another_entity_or_out_of_range_is_refused(
    item: dict[str, Any], message: str
) -> None:
    """A generic that the chosen entity lacks never reaches its map."""
    with pytest.raises(ValueError, match=re.escape(message)):
        entry("X", {"base": 0, **item})


def test_the_fields_of_the_entity_chosen_are_generics() -> None:
    """The mouse and the ltc2308 take their own generics."""
    mouse = _generics(
        {
            "kind": "ps2",
            "device": "mouse",
            "base": 0,
            "filter_cycles": 4,
            "init_timeout_cycles": 1000,
        }
    )
    check_equal(
        mouse,
        [
            "filter_cycles => 4",
            "init_timeout_cycles => 1000",
            "inhibit_cycles => 6000",
            "timeout_cycles => 1000000",
            "packet_timeout_cycles => 5000000",
        ],
    )
    adc = _generics(
        {
            "kind": "adc",
            "chip": "ltc2308",
            "base": 0,
            "sclk_hz": 5000000,
            "convst_ns": 120,
            "channel_latency": 0,
        }
    )
    check_equal(
        adc,
        [
            "clock_hz => 50000000",
            "sclk_hz => 5000000",
            "channel_latency => 0",
            "convst_ns => 120",
        ],
    )


def test_every_field_names_a_known_type_and_a_valid_entity() -> None:
    """The registry only uses the types and entities it defines."""
    for kind in kinds.EXTERNAL.values():
        names = [f.name for f in kind.fields]
        check_equal(len(names), len(set(names)), kind.name)
        for spec in kind.fields:
            check(spec.type in ("int", "bool", "choice", "hex", "addr7"))
            check(set(spec.only) <= set(kind.variants), spec.name)
            check(spec.generic != "", spec.name)


def test_wifi_and_mipi_fields_become_generics() -> None:
    """Each field is the generic of the entity of the same name."""
    wifi = _generics(
        {
            "kind": "wifi",
            "base": 0,
            "reset_pulse_ms": 20,
            "spi_rx_fifo_depth": 8,
            "uart_baud_freq": 576,
            "run_at_reset": True,
            "opt_flow_control": False,
        }
    )
    check_equal(
        wifi,
        [
            "clock_hz => 50000000",
            "reset_pulse_ms => 20",
            "spi_rx_fifo_depth => 8",
            "uart_baud_freq => 576",
            "run_at_reset => true",
            "opt_flow_control => false",
        ],
    )
    mipi = _generics(
        {"kind": "mipi", "base": 0, "lanes": 1, "fb_line_bytes": 64}
    )
    check_equal(mipi, ["lanes => 1", "fb_line_bytes => 64"])


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"kind": "mipi", "lanes": 5}, "must be at most 4"),
        ({"kind": "mipi", "lanes": 0}, "must be at least 1"),
        ({"kind": "mipi", "default_dt": 64}, "must be at most 63"),
        ({"kind": "mipi", "fb_line_bytes": 2}, "must be at least 4"),
        ({"kind": "wifi", "reset_pulse_ms": 0}, "must be at least 1"),
        ({"kind": "wifi", "run_at_reset": 1}, "must be of type bool"),
    ],
)
def test_a_wifi_or_mipi_field_out_of_range_is_refused(
    item: dict[str, Any], message: str
) -> None:
    """The limits of the generics are checked on reading."""
    with pytest.raises(ValueError, match=re.escape(message)):
        entry("X", {"base": 0, **item})


def test_tmds_fields_become_generics_with_no_clock_or_ddc() -> None:
    """The mode fields are generics of `hdmi_tmds_tx`, with no clock."""
    found = _generics(
        {
            "kind": "hdmi_tmds",
            "base": 0,
            "fb_width": 160,
            "pixel_format": "direct",
            "h_sync_positive": False,
            "pixel_clock_khz": 27000,
        }
    )
    check_equal(
        found,
        [
            "fb_width => 160",
            'pixel_format => "direct"',
            "h_sync_positive => false",
            "pixel_clock_khz => 27000",
        ],
    )
    names = {f.name for f in kinds.EXTERNAL["hdmi_tmds"].fields}
    check(names.isdisjoint({"clock_hz", "opt_init", "scl_hz"}))


def test_a_tmds_field_of_the_adv7513_is_refused() -> None:
    """The sequencer fields of `hdmi` do not exist in `hdmi_tmds`."""
    with pytest.raises(ValueError, match="opt_init"):
        entry("X", {"kind": "hdmi_tmds", "base": 0, "opt_init": True})


@pytest.mark.parametrize(
    ("kind", "key", "new"),
    [
        ("ir", "raw_enable", "opt_raw"),
        ("lcd", "auto_init", "auto_start"),
        ("audio", "autostart", "auto_start"),
        ("audio", "tone_freq", "tone_hz"),
        ("audio", "xck_freq", "xck_hz"),
        ("hdmi", "init_enable", "opt_init"),
        ("hdmi", "i2c_freq", "scl_hz"),
        ("i2c", "scl_freq", "scl_hz"),
        ("eth", "mdc_freq_hz", "mdc_hz"),
    ],
)
def test_a_renamed_key_says_the_new_name(
    kind: str, key: str, new: str
) -> None:
    """The old key is refused and the message gives the new one."""
    with pytest.raises(ValueError, match=f"X.{key} was renamed {new}"):
        entry("X", {"kind": kind, "base": 0, key: 1})


@pytest.mark.parametrize(("old", "new"), [(True, "false"), (False, "true")])
def test_the_old_usb_polarity_asks_for_the_inverted_value(
    old: bool, new: str
) -> None:
    """`int_active_low` is the inverse of `int_active_high`."""
    with pytest.raises(ValueError, match=f"write int_active_low: {new}"):
        entry("X", {"kind": "usb", "base": 0, "int_active_high": old})


@pytest.mark.parametrize("value", [True, False])
def test_the_usb_polarity_reaches_the_bridge(value: bool) -> None:
    """The value of `int_active_low` is the generic as written."""
    found = _generics({"kind": "usb", "base": 0, "int_active_low": value})
    check_equal(found, [f"int_active_low => {str(value).lower()}"])
