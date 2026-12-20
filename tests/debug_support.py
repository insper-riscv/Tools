"""A plataforma compartilhada pelos testes da sessão de depuração."""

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
    """Grava uma plataforma com a boot memory em 0, como as reais.

    Parameters
    ----------
    folder : Path
        Onde gravar o `platform.yaml`.
    extensions : str
        A lista `core.extensions`, sem os colchetes.
    instructions : str
        O tamanho da memória de instruções em 0x1000.
    extra : str, optional
        Mais YAML no final, como `peripherals`.

    Returns
    -------
    Path
        O arquivo.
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
