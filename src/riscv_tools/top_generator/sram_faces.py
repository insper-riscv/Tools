"""Liga ao subsistema da SRAM as faces do SoC ou de um decodificador."""

from riscv_tools.memory_choice import memory, sram_split
from riscv_tools.top_generator import backends, sram_chip
from riscv_tools.top_generator.spec import TopSpec


def _cached(spec: TopSpec) -> bool:
    """Diz se a busca passa pela cache de instruções."""
    choice = memory.resolve(spec.platform)
    return choice is None or choice.mem_l1i


def code(spec: TopSpec, face: str, delta: int) -> tuple[list[str], str]:
    """Declara a face de leitura de instruções e a liga à SRAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    face : str
        `fl` com uma memória de instruções, `sr` entre várias.
    delta : int
        O endereço do SoC menos o byte do chip.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo.
    """
    signals = backends.template("code_face_signals").format(face=face)
    declared = signals.rstrip().split("\n")
    cached = _cached(spec)
    if not cached:
        declared.append("\tsignal sxc_served : std_logic;")
    return declared, sram_chip.code_glue(face, delta, cached)


def side(spec: TopSpec, region: str) -> tuple[list[str], str]:
    """Liga um lado de uma memória só que está na SRAM.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    region : str
        `rom` ou `ram`.

    Returns
    -------
    tuple of (list of str, str)
        Os sinais e o corpo.
    """
    use = sram_split.uses(spec.platform)[region]
    if region == "instr":
        return code(spec, "fl", use.base - use.offset)
    signals = backends.template("soc_ram_signals").rstrip().split("\n")
    return signals, sram_chip.data_glue(spec, use.base - use.offset)
