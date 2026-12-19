"""The platform shared by the tests of the debug session."""

from pathlib import Path

#: Os argumentos de `debug` sobre o programa e a plataforma dos testes.
DEBUG_ARGS = ("debug", "program.elf", "--platform", "platform.yaml")

_SEGMENT = """\
    - type: emulated
      base: {base}
      size: {size}
      on_bus: true
      latency: {{first: 24, next: 4}}
      sector_bytes: 4096
      cache:
        size_bits: 32768
"""


def write_debug_platform(
    folder: Path, extensions: str, instructions: str, extra: str = ""
) -> Path:
    """Write a platform with its boot memory at 0, as the real ones.

    Parameters
    ----------
    folder : Path
        Where to write `platform.yaml`.
    extensions : str
        The `core.extensions` list, without the brackets.
    instructions : str
        The size of the instruction memory at 0x1000.
    extra : str, optional
        More YAML at the end, such as `peripherals`.

    Returns
    -------
    Path
        The file.
    """
    text = (
        "platform: debug-test\n"
        f"core: {{xlen: 32, base: I, extensions: [{extensions}]}}\n"
        "memory:\n"
        "  boot: {base: 0x00000000, size: 4K}\n"
        "  instructions:\n"
        + _SEGMENT.format(base="0x00001000", size=instructions)
        + "  data:\n"
        + _SEGMENT.format(base="0x40000000", size="64K")
        + "boot: {entry: 0x00001000, wait_restart: 0x00000100}\n"
        + extra
    )
    path = folder / "platform.yaml"
    path.write_text(text, encoding="utf-8")
    return path
