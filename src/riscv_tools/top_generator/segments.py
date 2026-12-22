"""Compõe várias memórias de instrução atrás do decodificador de faixas.

Cada memória tem a sua face (os sinais do contrato do chip de FLASH) e o
`mem_range_decoder` do Memory as junta na única face de memória de
instruções do SoC. A FLASH NOR e a SDRAM existem uma vez e têm as faces
`fx` e `sf`, e cada emulada tem `em<posição>`; nenhuma usa `fl`, que o
VHDL confundiria com os pinos `FL_` da NOR. Os blocos de uma memória são
os mesmos do topo de uma memória só; este módulo troca os nomes que
colidiriam e liga as faces.
"""

from dataclasses import dataclass

from riscv_tools.memory_choice import memory
from riscv_tools.memory_map.parts import (
    Part,
    contiguous,
    direct_window,
    parts,
)
from riscv_tools.top_generator import backends, lut
from riscv_tools.top_generator.spec import TopSpec

# Um bloco de memória M10K no modo 2048x5, como o da memória de
# instruções única.
_BLOCK_DEPTH = 2048
_DEFAULT_FIRST = 24
_DEFAULT_NEXT = 4
# As caches copiam a linha nos quatro ciclos depois do avanço, então a
# resposta de um buraco, que zera o dado, espera como um chip.
HOLE_WAIT = 3
# O que o bloco da NOR conta a partir do início da memória de
# instruções, que é o da primeira memória.
_NOR_BASE = "INSTR_BASE_KIB * 1024"
_NOR_IDLE = (
    "\t-- Sem controlador de FLASH nesta NOR, os comandos ficam parados.\n"
    "\t{cmd}_valid <= '0';\n"
    "\t{cmd}_op <= (others => '0');\n"
    "\t{cmd}_addr <= (others => '0');\n"
    "\t{cmd}_buf_data <= (others => '0');\n\n"
)


@dataclass(frozen=True)
class Block:
    """Os sinais e o corpo que o backend de uma memória escreveu.

    Parameters
    ----------
    signals : list of str
        As declarações.
    body : str
        As instâncias e as atribuições.
    """

    signals: list[str]
    body: str


def face(part: Part) -> str:
    """Dá o prefixo dos sinais da face de uma memória.

    Parameters
    ----------
    part : Part
        A memória.

    Returns
    -------
    str
        `fx` (NOR), `sf` (SDRAM), `sr` (SRAM) ou `em<posição>`.
    """
    named = {"nor": "fx", "sdram": "sf", "sram": "sr"}
    return named.get(part.device or "", f"em{part.index}")


def _renamed(block: Block, pairs: tuple[tuple[str, str], ...]) -> Block:
    """Troca nomes de sinais e de constantes num bloco."""
    signals = "\n".join(block.signals)
    body = block.body
    for old, new in pairs:
        signals = signals.replace(old, new)
        body = body.replace(old, new)
    return Block(signals.split("\n"), body)


def first_emulated(block: Block, part: Part) -> Block:
    """Adapta o backend emulado de instruções à primeira memória.

    O bloco é o da memória de instruções única, com o carregador da JTAG
    e o chip de comandos, sobre um armazenamento do tamanho da primeira
    memória.

    Parameters
    ----------
    block : Block
        O backend da memória de instruções emulada.
    part : Part
        A primeira memória.

    Returns
    -------
    Block
        Com a face `em0`, o seu tamanho e o seu pedido de reset.
    """
    renamed = _renamed(
        block,
        (
            ("fl_", f"{face(part)}_"),
            ("INSTR_STORAGE_BYTES", "INSTR0_STORAGE_BYTES"),
            ("flash_halt", "em0_halt"),
        ),
    )
    size = (
        f"\tconstant INSTR0_STORAGE_BYTES : positive := {part.storage_bytes};"
    )
    return Block([size, *renamed.signals], renamed.body)


def emulated(part: Part) -> Block:
    """Escreve o backend de uma memória emulada depois da primeira.

    Parameters
    ----------
    part : Part
        A memória.

    Returns
    -------
    Block
        O chip com latência sobre um bloco iniciado pelo bitstream.
    """
    words = part.storage_bytes // 4
    bits = (words - 1).bit_length()
    fields = {
        "index": part.index,
        "face": face(part),
        "base": part.base,
        "first": part.latency.get("first", _DEFAULT_FIRST),
        "nxt": part.latency.get("next", _DEFAULT_NEXT),
        "storage": part.storage_bytes,
        "words": words,
        "bits": bits,
        "high": bits + 1,
        "depth": _BLOCK_DEPTH if words >= _BLOCK_DEPTH else 0,
    }
    body = backends.template("segment_body").format(**fields)
    if part.storage == "lut":
        label = f"{face(part)}_store_inst"
        body = lut.swap(body, label, "lut_segment_store", **fields)
    return Block(
        backends.template("segment_signals")
        .format(**fields)
        .rstrip()
        .split("\n"),
        body,
    )


def nor(
    block: Block, part: Part, commanded: bool, first_on_bus: int = 0
) -> Block:
    """Adapta o backend da FLASH NOR à posição dela.

    Como primeira memória ele conta o deslocamento a partir do início da
    memória de instruções, como o da memória de instruções única. Depois
    dela, conta a partir do início da própria faixa. O controlador de
    FLASH só alcança a primeira memória do barramento: nas demais
    posições a face dos comandos fica em zero, como na primeira sem o
    controlador, e os zeros só são escritos aqui quando o backend não os
    escreveu, porque um sinal não pode ter dois drivers.

    Parameters
    ----------
    block : Block
        O backend da NOR.
    part : Part
        A memória.
    commanded : bool
        A plataforma tem o controlador de FLASH.
    first_on_bus : int, optional
        A posição da primeira memória do barramento: 1 quando a primeira
        está dentro do núcleo.

    Returns
    -------
    Block
        O bloco adaptado.
    """
    cmd = "fcmd"
    reached = commanded and part.index == first_on_bus
    if part.index:
        block = _renamed(block, ((_NOR_BASE, str(part.base)),))
        if not reached:
            cmd = "ncmd"
            block = _renamed(block, (("fcmd_", f"{cmd}_"),))
    if reached or f"{cmd}_valid <=" in block.body:
        return block
    return Block(block.signals, _NOR_IDLE.format(cmd=cmd) + block.body)


def sdram(block: Block) -> Block:
    """Separa os nomes da SDRAM dos das outras memórias.

    Parameters
    ----------
    block : Block
        O backend da SDRAM.

    Returns
    -------
    Block
        Com a face `sf` e `sd_halt` no lugar de `flash_halt`.
    """
    return _renamed(block, (("fl_", "sf_"), ("flash_halt", "sd_halt")))


def _halt(blocks: list[Block]) -> Block:
    """Junta os pedidos de reset do núcleo dos carregadores."""
    declared = "\n".join(line for block in blocks for line in block.signals)
    asked = [name for name in ("em0_halt", "sd_halt") if name in declared]
    if not asked:
        return Block([], "")
    return Block(
        ["\tsignal flash_halt : std_logic;"],
        f"\tflash_halt <= {' or '.join(asked)};\n\n",
    )


def _glue(part: Part, i: int) -> str:
    """Liga a face de uma memória à posição `i` do decodificador."""
    name = face(part)
    return (
        f"\t{name}_addr <= rs_addr;\n"
        f"\t{name}_line <= rs_line;\n"
        f"\t{name}_rden <= rs_rden({i});\n"
        f"\t{name}_adv <= rs_adv({i});\n"
        f"\trs_ready({i}) <= {name}_ready;\n"
        f"\trs_busy({i}) <= {name}_busy;\n"
        f"\trs_rdata({32 * i + 31} downto {32 * i}) <= {name}_rdata;\n"
        f"\trs_rdx({96 * i + 95} downto {96 * i}) <= {name}_rdx;\n"
    )


def _decoder(spec: TopSpec, several: list[Part]) -> Block:
    """Escreve o decodificador de faixas e as ligações das faces."""
    window = max(
        memory.MIN_WINDOW_BITS, memory.cache_window_bits(spec.platform)
    )
    count = len(several)
    signals = backends.template("range_signals").format(
        high=count - 1, data_high=32 * count - 1, line_high=96 * count - 1
    )
    # A ponte da SDRAM e a SRAM só trocam o dado lido na borda do avanço
    # quando há cache de instruções. Sem ela a ponte mostra o dado no
    # ready (ver `riscv_tools.top_generator.sdram`) e a face da SRAM o
    # entrega um ciclo depois.
    choice = memory.resolve(spec.platform)
    cached = choice is not None and choice.mem_l1i
    late = [
        str(cached and p.device in ("sdram", "sram")).lower() for p in several
    ]
    starts = [(p.base % (1 << window)) // 1024 for p in several]
    # Sem buracos o decodificador deduz as faixas dos tamanhos. Depois
    # de uma memória dentro do núcleo, a memória de instruções começa no
    # fim da janela.
    direct = direct_window(spec.platform)
    loose = ""
    if not contiguous(several) or direct not in (None, several[0].base):
        listed = _vector([str(start) for start in starts])
        loose = f"bases_kib => ({listed}), hole_wait => {HOLE_WAIT}, "
    body = backends.template("range_body").format(
        slaves=count,
        window=window,
        base_kib=starts[0],
        loose=loose,
        sizes=_vector([str(p.size // 1024) for p in several]),
        late=_vector(late),
    )
    glue = "\n".join(_glue(part, i) for i, part in enumerate(several))
    return Block(signals.rstrip().split("\n"), f"{body}\n{glue}")


def _vector(values: list[str]) -> str:
    """Escreve um vetor; o de um elemento precisa do índice."""
    if len(values) == 1:
        return f"0 => {values[0]}"
    return ", ".join(values)


def compose(spec: TopSpec, blocks: list[Block]) -> Block:
    """Junta os backends das memórias ao decodificador.

    Parameters
    ----------
    spec : TopSpec
        O topo.
    blocks : list of Block
        Um backend por memória, na ordem delas, já adaptado; o da
        primeira dentro do núcleo não é escravo do decodificador.

    Returns
    -------
    Block
        Os sinais e o corpo do lado de instruções.
    """
    on_bus = [p for p in parts(spec.platform) if not p.direct]
    found = [_decoder(spec, on_bus), _halt(blocks), *blocks]
    return Block(
        [line for block in found for line in block.signals],
        "\n".join(block.body for block in found if block.body),
    )


def notes_of(several: list[Part]) -> list[str]:
    """Avisa como cada memória depois da primeira recebe o conteúdo.

    Parameters
    ----------
    several : list of Part
        As memórias.

    Returns
    -------
    list of str
        Um aviso por memória emulada ou NOR depois da primeira.
    """
    text = {
        "emulated": (
            "is loaded only by the bitstream (init_flash{index}.mif): "
            "rebuild to change it"
        ),
        "flash": (
            "is a NOR chip after the first memory: no tool writes it, "
            "program the chip beforehand"
        ),
    }
    return [
        f"W instruction memory {part.index} "
        + text[part.kind].format(index=part.index)
        for part in several[1:]
        if part.kind in text
    ]
